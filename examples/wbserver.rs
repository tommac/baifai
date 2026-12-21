//! Restricted SCGI transport for the separately guest-built baifaiWbServer.
//! The worker accepts no programs, filenames or upstream addresses from clients.
#![forbid(unsafe_code)]

use baifai::ir::{Module, NodeKind, Type};
use baifai::vm::{RuntimeValue as V, Vm, VmConfig};
use baifai::Compiler;
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::fs;
use std::io::{self, BufReader, Read, Write};
use std::os::unix::net::{UnixListener, UnixStream};
use std::path::Path;
use std::time::{Duration, Instant};

const TIMEOUT: Duration = Duration::from_secs(3);
const LIMIT: usize = 12 * 1024;

fn invalid() -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, "invalid origin data")
}

fn require(ok: bool) -> io::Result<()> {
    if ok {
        Ok(())
    } else {
        Err(invalid())
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Manifest {
    program: String,
    files: BTreeMap<String, String>,
}

struct Asset {
    mime: String,
    etag: String,
    body: Vec<u8>,
}

struct Server {
    module: Module,
    assets: Vec<Asset>,
    paths: BTreeMap<String, i64>,
}

fn evaluate(module: &Module, name: &str, args: Vec<V>) -> io::Result<V> {
    let node = module.resolve_node(name).ok_or_else(invalid)?;
    require(
        node.kind == NodeKind::Fn
            && node.params.len() == args.len()
            && node
                .params
                .iter()
                .zip(&args)
                .all(|(t, a)| *t == a.runtime_type()),
    )?;
    let config = VmConfig {
        max_steps: 2048,
        max_depth: 16,
        ..VmConfig::pure_default()
    };
    Vm::new(module, config, None)
        .eval_function(node, args)
        .map_err(|_| invalid())
}

fn digest(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

fn safe_relative(name: &str) -> bool {
    name.len() <= 1024
        && name.split('/').all(|s| {
            !s.is_empty()
                && !s.starts_with('.')
                && s.bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b"-_.".contains(&b))
        })
}

impl Server {
    // All release inputs must be immutable and owned by the deployment user.
    // Read only explicitly listed files, once, before opening the socket.
    fn load(release: &Path) -> io::Result<Self> {
        let manifest: Manifest = serde_json::from_slice(&fs::read(release.join("manifest.json"))?)?;
        let image = fs::read(release.join("server.bf"))?;
        require(image.len() <= 1_048_576 && digest(&image) == manifest.program)?;
        let checked = Compiler::without_cache().compile_bytes(&image, "server.bf");
        require(checked.success() && !checked.is_partial())?;
        let module = checked.module.ok_or_else(invalid)?;
        require(module.total_proven && module.nodes.values().all(|n| n.effects.is_empty()))?;
        let mut paths = BTreeMap::new();
        let mut assets = Vec::new();
        let mut remaining = 32 * 1024 * 1024;
        let root = release.join("site").canonicalize()?;
        require(manifest.files.len() <= 4096)?;
        for (name, hash) in manifest.files {
            require(safe_relative(&name))?;
            let path = root.join(&name);
            require(path.canonicalize()? == path && path.is_file())?;
            let mut body = Vec::new();
            fs::File::open(path)?
                .take(remaining + 1)
                .read_to_end(&mut body)?;
            require(body.len() as u64 <= remaining && digest(&body) == hash)?;
            remaining -= body.len() as u64;
            let suffix = name.rsplit_once('.').ok_or_else(invalid)?.1;
            let V::Str(mime) = evaluate(&module, "mime", vec![V::str(suffix.into())])? else {
                return Err(invalid());
            };
            require(
                !mime.is_empty()
                    && mime
                        .bytes()
                        .all(|b| b.is_ascii_alphanumeric() || b"/+.-".contains(&b)),
            )?;
            let id = assets.len() as i64;
            assets.push(Asset {
                mime: mime.to_string(),
                etag: hash,
                body,
            });
            let url = format!("/{name}");
            if let Some(dir) = url.strip_suffix("/index.html") {
                paths.insert(format!("{dir}/"), id);
            }
            paths.insert(url, id);
        }
        require(paths.contains_key("/") && paths.contains_key("/404.html"))?;
        let server = Self {
            module,
            assets,
            paths,
        };
        let mut probe = Vec::new();
        server.respond(
            &server.catalog(),
            Request {
                channel: Channel::Site,
                host: "baifai.dev",
                method: "HEAD",
                uri: "/",
                validator: "",
            },
            &mut probe,
        )?;
        require(probe.starts_with(b"Status: 200 "))?;
        Ok(server)
    }

    fn catalog(&self) -> V {
        V::map(
            Type::Str,
            Type::I64,
            self.paths
                .iter()
                .map(|(name, id)| (V::str(name.clone()), V::I64(*id)))
                .collect(),
        )
    }

    fn respond(&self, catalog: &V, req: Request<'_>, mut out: impl Write) -> io::Result<()> {
        if let Channel::Edge {
            secure,
            challenge,
            limited,
            mcp,
        } = req.channel
        {
            let V::Tuple(policy) = evaluate(
                &self.module,
                "policy",
                vec![
                    V::str(req.host.into()),
                    V::str(req.method.into()),
                    V::Bool(secure),
                    V::Bool(challenge),
                    V::Bool(limited),
                    V::Bool(mcp),
                ],
            )?
            else {
                return Err(invalid());
            };
            let [V::Str(action), V::Str(hsts), V::Str(sniff), V::Str(referrer), V::Str(csp)] =
                policy.as_slice()
            else {
                return Err(invalid());
            };
            require(matches!(
                action.as_str(),
                "static"
                    | "mcp"
                    | "mcp-method"
                    | "book"
                    | "redirect-site"
                    | "redirect-book"
                    | "acme-site"
                    | "acme-book"
                    | "limited"
                    | "deny"
            ))?;
            let mut headers = format!("Status: 204 No Content\r\nX-WB-Action: {action}\r\n");
            for (key, value) in [
                ("Strict-Transport-Security", hsts),
                ("X-Content-Type-Options", sniff),
                ("Referrer-Policy", referrer),
                ("Content-Security-Policy", csp),
            ] {
                if !value.is_empty() {
                    require(
                        value.len() <= 1024
                            && value.bytes().all(|b| b.is_ascii_graphic() || b == b' '),
                    )?;
                    headers.push_str(&format!("{key}: {value}\r\n"));
                }
            }
            return write!(out, "{headers}\r\n");
        }
        let app = matches!(req.channel, Channel::App);
        let (path, query) = req.uri.split_at(req.uri.find('?').unwrap_or(req.uri.len()));
        let result = evaluate(
            &self.module,
            "route",
            vec![
                V::Bool(app),
                V::str(req.host.into()),
                V::str(req.method.into()),
                V::str(path.into()),
                catalog.clone(),
            ],
        )?;
        let V::Tuple(fields) = result else {
            return Err(invalid());
        };
        let [V::I64(status), V::I64(id), V::Bool(send)] = fields.as_slice() else {
            return Err(invalid());
        };
        match status {
            204 if app => out.write_all(b"Status: 204 No Content\r\nX-WB-Site: book\r\n\r\n"),
            403 => out.write_all(b"Status: 403 Forbidden\r\nContent-Length: 0\r\n\r\n"),
            405 if !app => out.write_all(
                b"Status: 405 Method Not Allowed\r\nAllow: GET, HEAD\r\nContent-Length: 0\r\n\r\n",
            ),
            301 if !app => {
                require(safe_relative(path.strip_prefix('/').ok_or_else(invalid)?))?;
                write!(out,"Status: 301 Moved Permanently\r\nLocation: {path}/{query}\r\nContent-Length: 0\r\n\r\n")
            }
            200 | 404 if !app => {
                let asset = self
                    .assets
                    .get(usize::try_from(*id).map_err(|_| invalid())?)
                    .ok_or_else(invalid)?;
                if let Channel::Asset { gzip, range } = req.channel {
                    let V::Str(mode) = evaluate(
                        &self.module,
                        "representation",
                        vec![
                            V::I64(*status),
                            V::str(asset.mime.clone()),
                            V::I64(asset.body.len() as i64),
                            V::Bool(gzip),
                            V::Bool(range),
                        ],
                    )?
                    else {
                        return Err(invalid());
                    };
                    require(matches!(mode.as_str(), "identity" | "range" | "gzip"))?;
                    write!(out, "X-WB-Representation: {mode}\r\n")?;
                }
                // Bound total VM calls even for long comma-separated lists.
                let tag = V::str(format!("\"{}\"", asset.etag));
                for item in req.validator.split(',').take(32).filter(|s| !s.is_empty()) {
                    let code = evaluate(
                        &self.module,
                        "conditional",
                        vec![V::I64(*status), V::str(item.trim().to_owned()), tag.clone()],
                    )?;
                    if code == V::I64(304) {
                        return write!(
                            out,
                            "Status: 304 Not Modified\r\nETag: \"{}\"\r\n\r\n",
                            asset.etag
                        );
                    }
                    require(code == V::I64(*status))?;
                }
                let label = if *status == 200 {
                    "200 OK"
                } else {
                    "404 Not Found"
                };
                write!(out,"Status: {label}\r\nContent-Type: {}\r\nContent-Length: {}\r\nETag: \"{}\"\r\n\r\n",
                       asset.mime,asset.body.len(),asset.etag)?;
                if *send {
                    out.write_all(&asset.body)?;
                }
                Ok(())
            }
            _ => Err(invalid()),
        }
    }
}

#[derive(Clone, Copy)]
enum Channel {
    Site,
    App,
    Edge {
        secure: bool,
        challenge: bool,
        limited: bool,
        mcp: bool,
    },
    Asset {
        gzip: bool,
        range: bool,
    },
}

struct Request<'a> {
    channel: Channel,
    host: &'a str,
    method: &'a str,
    uri: &'a str,
    validator: &'a str,
}

// One SCGI netstring per connection. The edge passes exactly these fields,
// never arbitrary headers, credentials, content or an application request URI.
fn frame(mut stream: impl Read) -> io::Result<Vec<u8>> {
    let mut len = 0;
    let mut b = [0];
    loop {
        stream.read_exact(&mut b)?;
        if b[0] == b':' {
            break;
        }
        require(b[0].is_ascii_digit() && (len > 0 || b[0] != b'0'))?;
        len = len * 10 + (b[0] - b'0') as usize;
        require(len <= LIMIT)?;
    }
    require(len > 0)?;
    let mut payload = vec![0; len];
    stream.read_exact(&mut payload)?;
    stream.read_exact(&mut b)?;
    require(b[0] == b',')?;
    Ok(payload)
}

fn parse(payload: &[u8]) -> io::Result<Request<'_>> {
    fn flag(s: &str) -> io::Result<bool> {
        match s {
            "1" => Ok(true),
            "0" => Ok(false),
            _ => Err(invalid()),
        }
    }
    let data = std::str::from_utf8(payload).map_err(|_| invalid())?;
    let mut fields = data.split('\0');
    let mut field = |key| {
        require(fields.next() == Some(key))?;
        fields.next().ok_or_else(invalid)
    };
    require(field("CONTENT_LENGTH")? == "0" && field("SCGI")? == "1")?;
    let name = field("CHANNEL")?;
    let host = field("HOST")?;
    let method = field("METHOD")?;
    let (channel, uri, validator) = match name {
        "site" => (Channel::Site, field("TARGET")?, field("VALIDATOR")?),
        "app" => (Channel::App, field("TARGET")?, ""),
        "edge" => (
            Channel::Edge {
                secure: flag(field("TLS")?)?,
                challenge: flag(field("CHALLENGE")?)?,
                limited: flag(field("LIMITED")?)?,
                mcp: flag(field("MCP")?)?,
            },
            "-",
            "",
        ),
        "asset" => (
            Channel::Asset {
                gzip: flag(field("GZIP")?)?,
                range: flag(field("RANGE")?)?,
            },
            field("TARGET")?,
            field("VALIDATOR")?,
        ),
        _ => return Err(invalid()),
    };
    require(
        validator
            .bytes()
            .all(|b| b.is_ascii_graphic() || b == b' ' || b == b'\t'),
    )?;
    require(fields.next() == Some("") && fields.next().is_none())?;
    require(!host.is_empty() && host.len() <= 255 && host.bytes().all(|b| b.is_ascii_graphic()))?;
    require(
        !method.is_empty() && method.len() <= 32 && method.bytes().all(|b| b.is_ascii_graphic()),
    )?;
    require(
        uri.len() <= 8192
            && uri.bytes().all(|b| b.is_ascii_graphic())
            && match channel {
                Channel::App | Channel::Edge { .. } => uri == "-",
                Channel::Asset { .. } => uri.starts_with('/') && !uri.contains('?'),
                Channel::Site => uri.starts_with('/'),
            },
    )?;
    Ok(Request {
        channel,
        host,
        method,
        uri,
        validator,
    })
}

fn serve(server: &Server, catalog: &V, socket: UnixStream) -> io::Result<()> {
    socket.set_read_timeout(Some(TIMEOUT))?;
    socket.set_write_timeout(Some(TIMEOUT))?;
    struct Timed<'a>(&'a UnixStream, Instant);
    impl Read for Timed<'_> {
        fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
            self.0.set_read_timeout(Some(
                TIMEOUT.checked_sub(self.1.elapsed()).ok_or_else(invalid)?,
            ))?;
            self.0.read(buf)
        }
    }
    let input = BufReader::new(Timed(&socket, Instant::now()));
    exchange(server, catalog, input, &socket)
}

fn exchange(
    server: &Server,
    catalog: &V,
    input: impl Read,
    mut output: impl Write,
) -> io::Result<()> {
    let data = frame(input);
    match data.as_ref().ok().and_then(|bytes| parse(bytes).ok()) {
        Some(req) => server.respond(catalog, req, &mut output),
        None => output.write_all(b"Status: 400 Bad Request\r\nContent-Length: 0\r\n\r\n"),
    }
}

fn main() -> io::Result<()> {
    let args: Vec<_> = std::env::args_os().collect();
    require(args.len() == 3)?;
    let server = Server::load(Path::new(&args[1]))?;
    // One bounded frame for offline integration tests with the same verified image.
    if args[2] == "--stdio" {
        return exchange(
            &server,
            &server.catalog(),
            io::stdin().lock(),
            io::stdout().lock(),
        );
    }
    let listener = UnixListener::bind(&args[2])?;
    eprintln!(
        "Ready: {} assets, guest {}",
        server.assets.len(),
        server.module.program_id()
    );
    std::thread::scope(|scope| {
        for _ in 0..4 {
            let listener = &listener;
            let server = &server;
            scope.spawn(move || {
                let catalog = server.catalog();
                for conn in listener.incoming() {
                    match conn {
                        Ok(socket) => {
                            if serve(server, &catalog, socket).is_err() {
                                eprintln!("origin request failed");
                            }
                        }
                        Err(_) => std::thread::sleep(Duration::from_millis(50)),
                    }
                }
            });
        }
    });
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn bounded_frame() {
        assert_eq!(frame(&b"3:abc,"[..]).unwrap(), b"abc");
        for bad in ["0:,", "-1:x,", "02:xx,", "1:x.", "12289:", "2:x,"] {
            assert!(frame(bad.as_bytes()).is_err());
        }
    }

    #[test]
    fn only_declared_metadata() {
        let input = "CONTENT_LENGTH\x000\0SCGI\x001\0CHANNEL\0site\0HOST\0baifai.dev\0METHOD\0GET\0TARGET\0/docs/?q=1\0VALIDATOR\0\0";
        assert_eq!(parse(input.as_bytes()).unwrap().uri, "/docs/?q=1");
        for bad in [
            input.replace("site", "app"),
            input.replace("site", "unknown"),
            input.replace("GET", "GET\r\n"),
            input.replace("/docs/", "//\n"),
            input.replace("HOST", "METHOD"),
            input.replace("docs", &"x".repeat(8193)),
            format!("{input}HOST\0duplicate\0"),
        ] {
            assert!(parse(bad.as_bytes()).is_err());
        }
    }

    #[test]
    fn bounded_listener_metadata() {
        let base = "CONTENT_LENGTH\x000\0SCGI\x001\0CHANNEL\0";
        let edge = format!("{base}edge\0HOST\0booksetter.com\0METHOD\0POST\0TLS\x001\0CHALLENGE\x000\0LIMITED\x000\0MCP\x000\0");
        let asset = format!("{base}asset\0HOST\0baifai.dev\0METHOD\0GET\0GZIP\x001\0RANGE\x000\0TARGET\0/docs/\0VALIDATOR\0\0");
        assert!(matches!(
            parse(edge.as_bytes()).unwrap().channel,
            Channel::Edge {
                secure: true,
                challenge: false,
                limited: false,
                mcp: false
            }
        ));
        assert!(matches!(
            parse(asset.as_bytes()).unwrap().channel,
            Channel::Asset {
                gzip: true,
                range: false
            }
        ));
        for bad in [
            edge.replace("TLS\x001", "TLS\0true"),
            edge.replace("MCP\x000", "MCP\0/mcp"),
            format!("{edge}TARGET\0/private\0"),
            asset.replace("/docs/", "/docs/?query"),
            asset.replace("RANGE", "GZIP"),
        ] {
            assert!(parse(bad.as_bytes()).is_err());
        }
    }

    #[test]
    fn manifest_names() {
        assert!(safe_relative("docs/foo-bar/guide_1.bfc"));
        for name in [
            "/etc/passwd",
            "../index.html",
            ".env",
            "dir/.file",
            "dir//a",
            "a%2fb",
            "a\\b",
            "a\r\n",
        ] {
            assert!(!safe_relative(name));
        }
    }
}
