/** FIELD 6 distance-only rows use a negative slot key. Several removed labels
 * may supply the same gap on one sheet. Combine their solids by minimum. */
export function gapCell(key:number, shape:readonly number[]) {
  return key < 0 ? (-1-key) % (shape[0]*shape[1]*shape[2]) : key;
}
export function unionFront(rows: Iterable<Int8Array>) {
  let result:Int8Array|undefined;
  for (const row of rows) {
    if (!result) result=row.slice();
    else for (let i=0;i<row.length;i++) result[i]=Math.min(result[i],row[i]);
  }
  return result;
}

/** Closed loops must be zipped as a unit. Group the overlapping clip boxes
 * of a sheet, in source order, leaving distant cuts independent. Merge to
 * a fixed point because a union can itself enclose another box. */
export function cutRegions(keys: Iterable<number>, point: (key:number)=>number[], reach: number[]) {
  type Region = {keys:number[]; lo:number[]; hi:number[]};
  const regions:Region[]=[];
  for(const key of Array.from(keys).sort((a,b)=>a-b)){
    const lo=point(key),hi=lo.slice();
    let members=[key];
    for(let i=0;i<regions.length;){
      const r=regions[i];
      if(reach.some((d,a)=>lo[a]>r.hi[a]+d || hi[a]<r.lo[a]-d)){i++;continue;}
      let grew=false;
      for(let a=0;a<reach.length;a++){
        if(r.lo[a]<lo[a]){lo[a]=r.lo[a];grew=true;}
        if(r.hi[a]>hi[a]){hi[a]=r.hi[a];grew=true;}
      }
      let add=r.keys;
      if(add.length>members.length)[members,add]=[add,members];
      for(const k of add)members.push(k);
      regions.splice(i,1);
      if(grew)i=0;
    }
    regions.push({keys:members,lo,hi});
  }
  for(const r of regions)r.keys.sort((a,b)=>a-b);
  return regions.sort((a,b)=>a.keys[0]-b.keys[0]);
}
