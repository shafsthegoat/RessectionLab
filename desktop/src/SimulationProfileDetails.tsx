import type {SimulationProfile} from './surgical-types';

function label(key:string) {
  const words=key.replace(/^RESECTIONLAB_(NATIVE_|SANDBOX_)?/,'').toLowerCase().replaceAll('_',' ');
  return words.charAt(0).toUpperCase()+words.slice(1);
}

export function SimulationProfileDetails({profile}:{profile?:SimulationProfile}) {
  if(!profile) return null;
  const rows=Object.entries(profile.overrides).sort(([a],[b])=>a.localeCompare(b));
  if(!rows.length)return <p className="surgical-note">No profile overrides</p>;
  return <div className="sandbox-overrides">
    <strong>Profile overrides</strong>
    <dl>{rows.map(([key,value])=><div key={key}>
      <dt title={key}>{label(key)}</dt><dd>{value??'From scene'}</dd>
    </div>)}</dl>
  </div>;
}
