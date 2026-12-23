// The original BAIFAI optics supply the sky endpoints, perspective and aim.
// GPU grid traversal replaces the sphere list and plane intersections.
const fragment = `#version 300 es
precision highp float;
precision highp int;
uniform highp usampler3D blocks;
uniform vec3 eye, ahead, rightward, upward, skyTop, skyBase, selected;
uniform vec3 relics[3];
uniform vec2 screen;
uniform float seconds, slope;
out vec4 pixel;

const vec3 light = vec3(-0.531,0.797,0.289);
const vec3 sun = vec3(0.292,0.294,-0.910);
const float sea = 8.58;
float hash(vec2 p) {
  vec3 a = fract(p.xyx*vec3(.1031,.1030,.0973));
  a += dot(a,a.yzx+33.33);
  return fract((a.x+a.y)*a.z);
}
float noise(vec2 p) {
  vec2 i=floor(p), f=fract(p);
  f=f*f*(3.-2.*f);
  return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),
             mix(hash(i+vec2(0,1)),hash(i+1.),f.x),f.y);
}
vec3 mist(vec3 d) {
  return mix(vec3(.86,.946,.964), vec3(1.,.90,.68),pow(max(0.,dot(d,sun)),8.)*.7);
}
vec3 sky(vec3 d) {
  float h=max(d.y,0.);
  float s=max(dot(d,sun),0.);
  vec3 zenith=skyTop*vec3(.45,1.07,.97);
  vec3 base=mix(skyBase*vec3(.74,1.16,1.),mist(d),.56);
  vec3 c=mix(base,zenith,1.-exp(-h*3.6));
  c+=vec3(.34,.26,.09)*pow(s,21.)+vec3(.39,.31,.14)*pow(s,228.);
  if (h>.022) {
    vec2 q=d.xz/(h+.02)*vec2(1.08,1.95)+vec2(seconds*.009,4.);
    vec2 p=floor(q*14.)/14.;
    float v=noise(p*.67)*.72+noise(p*1.9)*.22+noise(p*4.7)*.06;
    float band=smoothstep(.075,.175,h);
    float cloud=smoothstep(.584,.594,v)*band*(1.-smoothstep(.95,.99,s));
    vec3 white=mix(vec3(.82,.913,1.),vec3(1.,.995,.91),smoothstep(.56,.63,v));
    c=mix(c,white+vec3(.14,.07,.0)*pow(s,8.),cloud*.94);
  }
  if (s>.9984) c=vec3(1.5,1.35,.93);
  // A distant coast beyond the buildable islands.
  vec2 arc=floor(d.xz*290.)/16.;
  float peaks=.025+noise(arc*.7)*.093+noise(arc*2.)*.027;
  if (h<peaks) c=mix(mist(d),vec3(.38,.66,.83),.29+.17*h);
  if (h<peaks*.51) c=mix(mist(d),vec3(.24,.55,.73),.46);
  return c;
}
bool outside(ivec3 c) {
  return any(lessThan(c,ivec3(0))) || any(greaterThanEqual(c,ivec3(128,48,128)));
}
int block(ivec3 c) {
  return outside(c) ? 0 : int(texelFetch(blocks,c.xzy,0).r);
}
float solid(ivec3 p) {
  int m=block(p);
  return m>0 && m<16 ? 1. : 0.;
}
struct Hit { int id; ivec3 cell; vec3 n; float t; };
vec3 safeDir(vec3 d) { return mix(d,vec3(.000001),lessThan(abs(d),vec3(.000001))); }
// Crossed pixel-cutout plants. They neither obstruct walks nor intercept edits.
int sprig(vec3 o, vec3 d, ivec3 c, int id, inout float t, float end) {
  vec3 a=o-vec3(c);
  vec2 f=(vec2(a.z,1.-a.z)-a.x)/safeDir(vec3(d.x-d.z,d.x+d.z,1.)).xy;
  float r=hash(vec2(c.xz));
  for (int i=0;i<2;i++) {
    float s=f[i];
    if (s<t || s>end) continue;
    vec3 pos=a+s*d;
    float u=floor(pos.x*12.), y=floor(pos.y*12.);
    float tip=4.+floor(3.*r);
    float spread=abs(u-5.);
    if (id>=18 && y>=tip && y<=tip+2. && spread<=1. && spread+abs(y-tip-1.)<2.) {
      t=s; return id;
    }
    if (y<tip && (spread==0. || (spread<=4. && y<=spread && y>spread-2.))) {
      t=s; return 16;
    }
  }
  return 0;
}
Hit trace(vec3 o, vec3 ray, int budget, bool plants) {
  vec3 d=safeDir(ray);
  ivec3 c=ivec3(floor(o)), stepper=ivec3(sign(d));
  vec3 stride=abs(1./d), side=(vec3(c)+max(vec3(stepper),0.)-o)/d;
  vec3 n=vec3(0,1,0);
  float t=0.;
  for (int i=0;i<208;i++) {
    if (i>=budget || outside(c)) break;
    int id=int(texelFetch(blocks,c.xzy,0).r);
    if (id!=0) {
      if (id<16) return Hit(id,c,n,t);
      if (plants && t<28.) {
        int leaf=sprig(o,d,c,id,t,min(side.x,min(side.y,side.z)));
        if (leaf!=0) return Hit(leaf,c,vec3(0,1,0),t);
      }
    }
    if (side.x<=side.y && side.x<=side.z) {
      t=side.x; side.x+=stride.x; c.x+=stepper.x; n=vec3(-stepper.x,0,0);
    } else if (side.y<=side.z) {
      t=side.y; side.y+=stride.y; c.y+=stepper.y; n=vec3(0,-stepper.y,0);
    } else {
      t=side.z; side.z+=stride.z; c.z+=stepper.z; n=vec3(0,0,-stepper.z);
    }
  }
  return Hit(0,c,n,1000.);
}
vec3 paint(int m, vec2 uv, vec3 n, ivec3 cell) {
  vec2 tile=floor(uv*12.);
  vec2 seed=vec2(cell.xz)+float(cell.y)*vec2(29.,17.);
  float f=hash(tile+seed*13.);
  float v=hash(seed);
  float grit=.95+.075*step(.63,f)+.05*step(.86,f)-.061*step(f,.12)+.058*v;
  vec3 c=vec3(.52,.56,.62);
  if (m==1 && (n.y>0. || tile.y>=8.+floor(hash(vec2(tile.x,v))*3.))) {
    c=mix(vec3(.28,.70,.35),vec3(.71,.83,.31),noise(vec2(cell.xz)*.126)*.86+v*.14);
    if (n.y<=0.) c*=.91;
    if (f>.93) c+=vec3(.105,.072,.0);
  } else if (m==1 || m==13) {
    c=mix(vec3(.54,.301,.205),vec3(.72,.439,.235),v);
    if (f>.855) c*=1.15;
  } else if (m==14) {
    c=mix(vec3(.32,.327,.43),vec3(.585,.56,.60),.16+.4*v+.14*mod(float(cell.y),3.));
    if (tile.y==11.) c*=1.10;
  } else if (m==2 || m==11) {
    c=m==2 ? vec3(.95,.862,.685) : vec3(.18,.396,.42);
    if (min(min(tile.x,tile.y),min(11.-tile.x,11.-tile.y))==0.) c*=.87;
    if (m==11 && abs(tile.x-5.5)+abs(tile.y-5.5)==4.) c=vec3(1.,.72,.21);
  } else if (m==3 || m==4) {
    float row=floor(tile.y/4.);
    bool joint=mod(tile.y,4.)==0. || mod(tile.x+row*4.,m==3?12.:6.)==0.;
    c=m==3 ? vec3(.77,.45,.23) : vec3(.85,.322,.205);
    if (joint) c*=.69;
    else c*=.92+.17*hash(vec2(row,seed.x));
  } else if (m==5 || m==6 || m==12) {
    c=m==6 ? vec3(.99,.416,.43) : m==5 ? vec3(.175,.665,.42) : vec3(.084,.488,.417);
    float speck=hash(floor(tile/2.)+seed*9.);
    c*=.80+speck*.33+v*.12;
    if (f>.82) c+=m==6 ? vec3(.15,.21,.13) : vec3(.105,.09,.018);
    if (n.y>0.) c+=m==6 ? vec3(.07,.10,.065) : vec3(.112,.061,.0);
  } else if (m==7) c=vec3(1.,.844,.544);
  else if (m==8 || m==10) {
    float ring=abs(tile.x-5.5)+abs(tile.y-5.5);
    c=ring<4. || ring==6. ? vec3(1.38,1.04,.45) : vec3(1.12,.61,.078);
    if (m==10) c=ring<4.5 ? vec3(1.5,1.33,.73) : vec3(1.1,.76,.14);
  } else if (m==9) {
    c=vec3(.46,.254,.168)*(.76+hash(vec2(tile.x,v))*.49);
    if (abs(n.y)>0.) c=vec3(.74,.497,.298);
  } else if (m==16) c=mix(vec3(.24,.58,.165),vec3(.66,.856,.24),uv.y*1.7);
  else if (m==18) c=vec3(1.,.71,.11);
  else if (m==19) c=vec3(1.,.955,.85);
  return c*grit;
}
vec3 surface(Hit h, vec3 o, vec3 d, bool detail) {
  vec3 p=o+d*h.t, loc=clamp(p-vec3(h.cell),0.,1.);
  vec3 n=h.n;
  vec3 U=abs(n.x)>.5 ? vec3(0,0,1) : vec3(1,0,0);
  vec3 V=abs(n.y)>.5 ? vec3(0,0,1) : vec3(0,1,0);
  vec2 uv=vec2(dot(loc,U),dot(loc,V));
  if (h.id>=16) uv=loc.xy;
  vec3 albedo=paint(h.id,uv,n,h.cell);
  float ao=1.;
  float diffuse=max(0.,dot(n,light));
  float shade=1.;
  if (detail) {
    if (h.id<16) {
      ivec3 a=h.cell+ivec3(n);
      ivec3 u=ivec3(U)*(uv.x>.5?1:-1), v=ivec3(V)*(uv.y>.5?1:-1);
      vec2 w=abs(uv*2.-1.);
      ao=1.-.26*(w.x*solid(a+u)+w.y*solid(a+v))-.115*w.x*w.y*solid(a+u+v);
    }
    if (diffuse>0. && trace(p+n*.003,light,44,false).id!=0) shade=0.;
  }
  vec3 ambient=vec3(.55,.645,.791)*(.88+.15*n.y+.06*n.z);
  vec3 c=albedo*(ambient+vec3(.633,.523,.283)*diffuse*shade)*ao;
  if (h.id==8) c=albedo*.85;
  if (h.id==10) c=albedo*(1.1+.1*sin(seconds*3.));
  if (h.id==18 || h.id==19) c=albedo*1.14;
  if (detail && all(equal(vec3(h.cell), selected))) {
    float gap=min(min(uv.x,uv.y),min(1.-uv.x,1.-uv.y));
    c=mix(c,vec3(1.,1.,.865),gap<.022?.93:.09);
  }
  return mix(c,mist(d),1.-exp(-.000113*h.t*h.t));
}
vec3 water(vec3 p, vec3 d, float t, float bottom) {
  vec2 s=floor(p.xz*7.)/7.;
  float wave=noise(s*vec2(1.1,3.)+seconds*.36)+.25*noise(s*4.+seconds*.42);
  float rim=smoothstep(0.,2.7,bottom);
  vec3 c=mix(vec3(.35,.905,.821),vec3(.047,.64,.743),rim);
  c=mix(c,vec3(.097,.469,.74),smoothstep(3.,9.,bottom));
  vec3 r=reflect(d,vec3(0,1,0)); r.y+=(wave-.55)*.065;
  Hit reflection=trace(p+vec3(0,.006,0),r,70,false);
  vec3 rc=reflection.id>0 ? surface(reflection,p,r,false) : sky(r);
  c=mix(c,rc,.15+.41*pow(1.+d.y,5.));
  c+=vec3(.085,.089,.057)*(wave-.44);
  if (wave>1.016 || bottom<.24+.53*wave) c=mix(c,vec3(.9,1.,.956),.76);
  if (abs(r.x-sun.x)<.19 && wave>.81 && r.z<0.) c+=vec3(.58,.47,.31);
  return mix(c,mist(d),smoothstep(52.,168.,t));
}
void main() {
  vec2 uv=(2.*gl_FragCoord.xy-screen)/screen.y;
  vec3 d=normalize(ahead+slope*(uv.x*rightward+uv.y*upward));
  Hit h=trace(eye,d,208,true);
  vec3 col;
  float w=(sea-eye.y)/safeDir(d).y;
  if (eye.y>sea && w>0. && w<h.t) {
    col=water(eye+w*d,d,w,(w-h.t)*d.y);
    if(h.t<10.) col=mix(col,surface(h,eye,d,true),.69*(1.-smoothstep(6.,10.,h.t)));
  }
  else if (h.id==0) col=sky(d);
  else col=surface(h,eye,d,true);
  if (eye.y<sea) col=mix(col,vec3(.05,.65,.71),.42);
  for (int i=0;i<3;i++) {
    vec3 delta=relics[i]-eye;
    float t=dot(d,delta);
    if (t<0. || t>h.t+1.) continue;
    vec3 q=t*d-delta;
    float halo=exp(-dot(q,q)*.58);
    float glow=exp(-dot(q.xz,q.xz)*7.)*smoothstep(-.2,.45,q.y)*(1.-smoothstep(.6,5.,q.y));
    col+=vec3(1.,.65,.09)*(.52*halo+.44*glow)*(.94+.12*sin(seconds*2.));
  }
  col*=1.-.064*dot(uv,uv);
  pixel=vec4(col,1.);
}`;

function renderer(canvas, cells, stones) {
  const gl=canvas.getContext('webgl2',{alpha:false,antialias:false,depth:false});
  if (!gl) throw Error('Skyreef needs WebGL 2. Enable hardware acceleration and reopen this file.');
  const program=gl.createProgram();
  function shader(type,source) {
    const s=gl.createShader(type);
    gl.shaderSource(s,source);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s,gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(s));
    gl.attachShader(program,s);
  }
  shader(gl.VERTEX_SHADER,`#version 300 es
  void main(){
    vec2 p=vec2(gl_VertexID==1?3.:-1.,gl_VertexID==2?3.:-1.);
    gl_Position=vec4(p,0.,1.);
  }`);
  shader(gl.FRAGMENT_SHADER,fragment);
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program,gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(program));
  gl.useProgram(program);
  const texture=gl.createTexture(), tex=gl.TEXTURE_3D;
  gl.bindTexture(tex,texture);
  for (const p of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER]) gl.texParameteri(tex,p,gl.NEAREST);
  gl.pixelStorei(gl.UNPACK_ALIGNMENT,1);
  gl.texImage3D(tex,0,gl.R8UI,size,size,height,0,gl.RED_INTEGER,gl.UNSIGNED_BYTE,cells);
  const uniform=name=>gl.getUniformLocation(program,name);
  const uniforms=Object.fromEntries(['eye','ahead','rightward','upward','selected','seconds','screen'].map(k=>[k,uniform(k)]));
  const side=numbers(bf['rt.camera_ray_dir'](1024n,448n,1024n,1024n));
  gl.uniform1f(uniform('slope'), -side[0]/side[2]);
  gl.uniform3fv(uniform('skyBase'),floating(bf['rt.sky_color']([0n,0n,0n])));
  gl.uniform3fv(uniform('skyTop'),floating(bf['rt.sky_color']([0n,4096n,0n])));
  const relics=uniform('relics[0]');
  function locate() {
    gl.uniform3fv(relics,stones.flatMap(v=>cells[index(...v)]===10?v.map(x=>x+.5):[-500,-500,-500]));
  }
  locate();
  return {
    update(x,y,z) {
      gl.texSubImage3D(tex,0,x,z,y,1,1,1,gl.RED_INTEGER,gl.UNSIGNED_BYTE,cells,index(x,y,z));
      locate();
    },
    draw(pos,dir,yaw,pitch,selected,time,resolution) {
      const scale=Math.min(1,resolution/Math.sqrt(innerWidth*innerHeight));
      const w=Math.round(innerWidth*scale), h=Math.round(innerHeight*scale);
      if (canvas.width!==w || canvas.height!==h) {
        canvas.width=w; canvas.height=h;
        gl.viewport(0,0,w,h);
      }
      gl.uniform2f(uniforms.screen,w,h);
      gl.uniform1f(uniforms.seconds,time);
      gl.uniform3fv(uniforms.eye,floating(pos));
      gl.uniform3fv(uniforms.ahead,floating(dir));
      gl.uniform3f(uniforms.rightward,Math.cos(yaw),0,Math.sin(yaw));
      gl.uniform3f(uniforms.upward,-Math.sin(yaw)*Math.sin(pitch),Math.cos(pitch),Math.cos(yaw)*Math.sin(pitch));
      gl.uniform3fv(uniforms.selected,selected);
      gl.drawArrays(gl.TRIANGLES,0,3);
    }
  };
}
