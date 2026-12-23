// Mutable storage is owned by the host. Every guest call sees a read-only view.
const Q = 4096, size = 128, height = 48, plane = size * size;
const index = (x,y,z) => x + size*z + plane*y;
const numbers = v => v.map(Number);
const integers = v => v.map(x => BigInt(Math.round(x)));
const fixed = v => integers(v.map(x => x*Q));
const floating = v => v.map(x => Number(x)/Q);

function makeWorld(seed) {
  const cells = new Uint8Array(plane*height), trees = [], stones = [];
  const put = (x,y,z,id) => {
    if (x>=0 && x<size && y>=0 && y<height && z>=0 && z<size)
      cells[index(x,y,z)] = id;
  };
  for (let z=0; z<size; z++) for (let x=0; x<size; x++) {
    const [top,cap,tree,grass] = numbers(bf.column(BigInt(x), BigInt(z), BigInt(seed)));
    for (let y=0; y<=top; y++)
      put(x,y,z,Number(bf.stratum(BigInt(top-y),BigInt(cap),BigInt(x),BigInt(y),BigInt(z))));
    put(x,top+1,z,grass);
    if (tree) trees.push([x,top,z,tree]);
  }
  for (const [x,y,z,kind] of trees) {
    for (let i=-3; i<=3; i++) for (let j=1; j<=7; j++) for (let k=-3; k<=3; k++) {
      const id = Number(bf.tree(...integers([kind,i,j,k])));
      if (id) put(x+i,y+j,z+k,id);
    }
  }
  for (let n=0n; n<3n; n++) {
    const [x,,z] = numbers(bf.shrine(n));
    const y = 1+Number(bf.ground(...integers([x,z,seed])));
    for (let i=-4; i<=4; i++) for (let j=-3; j<=10; j++) for (let k=-2; k<=2; k++) {
      const id = Number(bf.gate(...integers([i,j,k])));
      put(x+i,y+j,z+k,id);
      if (id===10) stones.push([x+i,y+j,z+k]);
    }
  }
  return {cells, stones};
}
