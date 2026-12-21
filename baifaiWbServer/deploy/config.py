"""Render scoped Nginx changes. Refuse drift in the existing application proxy."""
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError("review changed Nginx location before upgrading")
    return text.replace(old, new)


def render(release, site, app):
    if not re.fullmatch("[0-9a-f]{16}", release):
        raise ValueError("release ID")
    def scgi(channel, method, target):
        base = (HERE/"scgi.nginx").read_text()
        text = (base.replace("RELEASE", release).replace("CHANNEL_NAME", channel)
                .replace("ORIGINAL_METHOD", method).replace("TARGET_PATH", target))
        return "\n".join("        " + line for line in text.splitlines())
    head, marker, _ = site.partition("    error_page 404 /404.html;")
    if not marker or "server_name baifai.dev;" not in head:
        raise ValueError("review changed static host")
    head = head.replace("# Static BAIFAI", "# BAIFAI")
    head = replace_once(head, "    root /var/www/baifai.dev/current;\n    index index.html;\n", "")
    site = head + """    add_header X-BAIFAI-Engine baifaiWbServer always;
    location / {
        scgi_force_ranges on;
""" + scgi("site", "$request_method", "$request_uri") + """
        scgi_param VALIDATOR $http_if_none_match;
    }
}
"""
    # Only this enumerated key can select the original application. Nginx
    # retains the original URI, request body, rate limits and proxy headers.
    app = replace_once(app, "    location / {", """    add_header X-BAIFAI-Engine baifaiWbServer always;
    location = /_wb_dispatch {
        internal;
""" + scgi("app", "$wb_method", "-") + """
    }
    location / {
        set $wb_method $request_method;
        auth_request /_wb_dispatch;
        auth_request_set $wb_site $upstream_http_x_wb_site;""")
    app = replace_once(app, "proxy_pass http://127.0.0.1:8080;", "proxy_pass http://$wb_pool;")
    return site, app + """
map $wb_site $wb_pool {
    default "";
    book 127.0.0.1:8080;
}
"""


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release")
    parser.add_argument("baseline", type=Path, help="private directory with both original vhosts")
    parser.add_argument("output", type=Path, help="unused staging directory outside sites-enabled")
    args = parser.parse_args()
    names = ("zz-baifai.dev", "booksetter")
    configs = render(args.release, *((args.baseline/name).read_text() for name in names))
    args.output.mkdir(mode=0o700)
    for name, text in zip(names, configs):
        (args.output/name).write_text(text)
