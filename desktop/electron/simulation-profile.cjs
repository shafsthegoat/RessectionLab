'use strict';

// Only choose a name and pass explicit requests. The Python episode resolves
// and records the full preset, including any individual environment overrides.
function launchProfile(args=process.argv, env=process.env) {
  const options=args.filter(arg=>arg==='--profile'||arg.startsWith('--profile='));
  if (options.length>1) throw Error('Choose one Sandbox profile');
  const selected=options[0]==='--profile' ? args[args.indexOf('--profile')+1] : options[0]?.slice('--profile='.length);
  const name=options.length ? selected : (env.RESECTIONLAB_SIMULATION_PROFILE??(args.includes('--hands')?'rehearse':'research'));
  if (name!=='research' && name!=='rehearse') throw Error('Expected --profile research or --profile rehearse');
  const slow=args.includes('--steering-1'), fast=args.includes('--steering-2');
  if (slow&&fast) throw Error('Choose one steering revision');
  const steering=env.RESECTIONLAB_NATIVE_STEERING??(slow?'1':fast?'2':undefined);
  if (steering!==undefined && steering!=='1' && steering!=='2') throw Error('Expected RESECTIONLAB_NATIVE_STEERING=1 or 2');
  return {name,steering};
}

function applyLaunchProfile(env, args=process.argv) {
  const {name,steering}=launchProfile(args,env);
  env.RESECTIONLAB_SIMULATION_PROFILE=name;
  if (steering) env.RESECTIONLAB_NATIVE_STEERING=steering;
  if (args.includes('--hands')&&args.includes('--edge-balance-2')) env.RESECTIONLAB_NATIVE_EDGE_BALANCE??='2';
}
module.exports={launchProfile,applyLaunchProfile};
