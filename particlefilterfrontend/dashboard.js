/* Default motion dashboard. Reference trajectories never become estimator inputs. */
const $ = id => document.getElementById(id);
const number = id => Number($(id).value);
const checked = id => $(id).checked;
const map = L.map('map', {zoomControl:false, preferCanvas:true}).setView([12.876952,77.53437],16);
L.control.zoom({position:'bottomright'}).addTo(map);
L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
  maxZoom:19, attribution:'© OpenStreetMap contributors'
}).addTo(map).on('tileerror', () => { $('map-status').textContent = 'Background tiles unavailable; cached road geometry still works.'; });
const pathLine = L.polyline([], {color:'#dc2626',weight:6,opacity:1}).addTo(map);
const rawFilterLine = L.polyline([], {color:'#7c3aed',weight:2,dashArray:'3 5'});
const baselineLine = L.polyline([], {color:'#aab3c0',weight:2,dashArray:'5 5'}).addTo(map);
const referenceLine = L.polyline([], {color:'#fb923c',weight:3}).addTo(map);
const gpsLine = L.polyline([], {color:'#fb923c',weight:3,dashArray:'3 3'}).addTo(map);
const particles = L.layerGroup().addTo(map);
let roadLayer, vehicle, baselineVehicle, uncertainty, headingLine, startMarker;
let startPosition=null, lastSession=null, lastSequence=-1, paused=false;
let downloadPending=false, referenceSamples=[];

async function api(path, options={}) {
  const response=await fetch('/api/localization'+path, options);
  const data=await response.json();
  if (!response.ok) throw new Error(typeof data.detail==='string'?data.detail:JSON.stringify(data.detail));
  return data;
}
const post=(path, body) => api(path, {method:'POST',headers:{'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body)});
const showError=error => { $('error-message').textContent=error.message||String(error); };
function layerVisible(layer, visible) { if (visible && !map.hasLayer(layer)) layer.addTo(map); else if (!visible && map.hasLayer(layer)) map.removeLayer(layer); }
function setPoint(latlng) {
  const mode=$('click-mode').value;
  const p=[latlng.lat,latlng.lng];
  if (mode==='start') {
    startPosition=p;
    if (!startMarker) startMarker=L.marker(p).addTo(map).bindTooltip('Manual start'); else startMarker.setLatLng(p);
    $('start-position').textContent=`Start: ${p.map(v=>v.toFixed(6)).join(', ')}`;
  }
}
map.on('click', e=>setPoint(e.latlng));
async function loadRoads() {
  try {
    const result=await api('/map');
    if (roadLayer) map.removeLayer(roadLayer);
    roadLayer=L.geoJSON(result.geojson,{style:{color:'#9ca3af',weight:3,opacity:.6},onEachFeature:(feature,layer)=>{
      layer.on('click',e=>{
        L.DomEvent.stopPropagation(e);
        setPoint(e.latlng);
        if(checked('align-road') && $('click-mode').value==='start') {
          const pts=feature.geometry.coordinates;
          let best=Infinity,heading=feature.properties.heading_deg;
          for(let i=1;i<pts.length;i++) {
            const a=L.latLng(pts[i-1][1],pts[i-1][0]),b=L.latLng(pts[i][1],pts[i][0]);
            const d=a.distanceTo(e.latlng)+b.distanceTo(e.latlng)-a.distanceTo(b);
            if(d<best) {best=d;heading=(Math.atan2(b.lat-a.lat,(b.lng-a.lng)*Math.cos(a.lat*Math.PI/180))*180/Math.PI+360)%360;}
          }
          $('heading').value=heading.toFixed(1);
        }
      });
    }}).addTo(map);
    $('map-status').textContent=`${result.geojson.features.length} directed road edges · ${result.source}`;
  } catch(error) { $('map-status').textContent=error.message; }
}
function request() {
  const kind=$('source-type').value;
  if(!startPosition) throw new Error('Click the map to select your starting position.');
  return {
    mode:kind,lat:startPosition[0],lon:startPosition[1],
    heading_deg:number('heading'),position_sigma_m:number('position-sigma'),heading_sigma_deg:number('heading-sigma'),
    enable_osm:checked('use-osm'),
    udp_port:number('udp-port'),
    arcore_settings:{forward_axis:$('forward-axis').value,right_axis:$('right-axis').value,yaw_sign:number('yaw-sign'),align_forward_on_start:checked('align-forward'),halt_on_pose_jump:checked('halt-on-jump')},
    simulation_speed_mps:number('sim-speed'),simulation_noise_m:number('sim-noise'),
    simulation_yaw_drift:number('sim-drift'),simulation_sequence:$('sim-sequence').value,
    playback_rate:number('playback-rate')
  };
}
function updateSourceControls() {
  const ar=$('source-type').value==='arcore';
  $('arcore-source-controls').hidden=!ar;
  $('arcore-diagnostics').hidden=!ar;
  $('simulation-controls').hidden=ar;
}
$('source-type').onchange=updateSourceControls;
$('mount-preset').onchange=()=>{
  const preset=$('mount-preset').value;
  if(preset==='custom')return;
  $('forward-axis').value=preset==='upright'?'-Y':'+Z';
  $('right-axis').value='-X';
  $('yaw-sign').value='1';
};
for(const id of ['forward-axis','right-axis','yaw-sign'])$(id).onchange=()=>{$('mount-preset').value='custom';};
async function start() {
  try {
    const data=request();
    $('error-message').textContent='';
    await post('/stop');
    await post('/start',data);
  } catch(error) {showError(error);}
}
$('start-live').onclick=start;
$('stop-live').onclick=()=>post('/stop').catch(showError);
$('pause-live').onclick=()=>{paused=!paused;post(`/pause?paused=${paused}`).catch(showError);};
$('reset-live').onclick=()=>post('/reset').then(clearTrails).catch(showError);
function clearTrails() {
  for(const line of [pathLine,rawFilterLine,baselineLine,referenceLine])line.setLatLngs([]);
  particles.clearLayers();
  for(const layer of [vehicle,baselineVehicle,uncertainty,headingLine])if(layer)map.removeLayer(layer);
  vehicle=baselineVehicle=uncertainty=headingLine=null;
  lastSequence=-1;
}
$('download-map').onclick=async()=>{
  try {
    const p=map.getCenter();
    await post('/map/download',{lat:p.lat,lon:p.lng,radius_m:number('map-radius')});
    downloadPending=true;
    $('map-status').textContent='Downloading drivable graph in background…';
  } catch(error){showError(error);}
};
$('reference-file').onchange=async e=>{
  const file=e.target.files[0];if(!file)return;
  try {
    const rows=(await file.text()).trim().split(/\r?\n/).map(s=>s.split(',').map(x=>x.trim()));
    const header=rows.shift(), ti=header.indexOf('timestamp_s'),la=header.indexOf('lat'),lo=header.indexOf('lon');
    if(Math.min(ti,la,lo)<0)throw new Error('Reference CSV needs timestamp_s,lat,lon columns.');
    referenceSamples=rows.map(r=>({t:Number(r[ti]),lat:Number(r[la]),lon:Number(r[lo])})).filter(r=>Number.isFinite(r.t)&&Number.isFinite(r.lat)&&Number.isFinite(r.lon)&&Math.abs(r.lat)<=90&&Math.abs(r.lon)<=180).sort((a,b)=>a.t-b.t);
    gpsLine.setLatLngs(referenceSamples.map(r=>[r.lat,r.lon]));
  } catch(error){showError(error);}
};
function trail(line,p) {const points=line.getLatLngs();points.push(p);if(points.length>10000)points.shift();line.setLatLngs(points);}
function fmt(n,d=2){return Number.isFinite(n)?n.toFixed(d):'n/a';}
async function poll() {
  try {
    const data=await api('/state');
    $('live-status').textContent=(data.status||'idle').toUpperCase();
    paused=data.status==='paused';
    if(data.error)showError(data.error);
    const stream=data.stream||{};
    const adapter=data.adapter||{};
    const alignment=data.alignment;
    $('alignment-status').textContent=adapter.status==='realignment_required'
      ? 'TRACKING LOST: stop and start a fresh aligned session. Motion is not being integrated.'
      : adapter.status?.startsWith('alignment_')
        ? `${adapter.status} | ${fmt(adapter.progress_m)} / ${fmt(adapter.required_m??1.5)} m. Keep the phone fixed and move straight along the entered heading.`
        : alignment?.ready
          ? `ALIGNED | fixed direction offset ${fmt(alignment.alignment_offset_deg,1)} deg | no distance scaling`
          : 'No learned alignment yet; use the settings selected before session start.';
    $('arcore-stream-display').textContent=`${stream.status||'idle'} | UDP ${fmt(stream.packet_rate_hz,0)} packets/s | unique poses ${fmt(stream.unique_pose_rate_hz,0)}/s | PF ${fmt(stream.particle_filter_rate_hz,1)}/s\nAge ${fmt(stream.last_packet_age_s,2)} s | malformed ${stream.malformed_packets??0} | queue drops ${stream.queue_overflows??0}\nAdapter: ${adapter.status||data.initialization||'waiting'} | accepted ${stream.accepted_pose_updates??0} | rejected ${stream.rejected_pose_updates??0} | duplicates ${stream.duplicate_poses??0} | discontinuities ${stream.discontinuities??0}`;
    if(data.session_id && data.session_id!==lastSession){clearTrails();lastSession=data.session_id;}
    if(data.log_path)$('log-path').textContent=`Session log: ${data.log_path}`;
    if(data.vehicle) {
      const v=data.vehicle,p=[v.lat,v.lon],h=v.heading_deg*Math.PI/180;
      $('coord-display').textContent=`${v.lat.toFixed(6)}, ${v.lon.toFixed(6)}\nHeading ${fmt(v.heading_deg,1)} deg from east | compass ${fmt((90-v.heading_deg+360)%360,1)} deg`;
      $('uncertainty-display').textContent=`${fmt(v.uncertainty_meters)} m spread | ${fmt(v.radius95_m)} m radius\nHeading SD ${fmt(v.heading_sigma_deg,1)} deg`;
      const m=data.motion||{};
      $('motion-display').textContent=`${m.status||'waiting'} | ${m.source||data.mode||'motion'}\nForward ${fmt(m.forward_delta_m,3)} m | right ${fmt(m.right_delta_m,3)} m | yaw ${fmt(m.yaw_delta_rad,3)} rad\nVertical diagnostic ${fmt(m.vertical_delta_m,3)} m | sender interval ${fmt(m.delta_time_s,3)} s`;
      $('distance-display').textContent=`${fmt(data.speed_mps)} m/s | accumulated ${fmt(data.distance_m)} m\nOdometry net displacement from start: ${fmt(data.baseline?.net_displacement_m)} m\nRejected ${(100*(data.rejection_rate||0)).toFixed(1)}%`;
      $('filter-display').textContent=`${data.particle_count} particles | ESS ${fmt(data.effective_sample_size,0)}\nOSM ${data.enable_osm?'ON':'OFF'} | ${data.diagnostics?.road_status||'n/a'} | ${data.road_hypotheses?.length??0} road hypotheses`;
      $('performance-display').textContent=`${fmt(stream.particle_filter_rate_hz,1)} particle-filter updates/s\n${fmt(data.timestamp_s)} s`;
      if(!vehicle){vehicle=L.circleMarker(p,{radius:7,color:'#38bdf8',fillOpacity:1}).addTo(map);uncertainty=L.circle(p,{color:'#38bdf8',fillOpacity:.12,weight:1}).addTo(map);headingLine=L.polyline([],{color:'#f59e0b',weight:2,dashArray:'5 5'}).addTo(map).bindTooltip('Heading indicator, not travelled path');}
      vehicle.setLatLng(p);uncertainty.setLatLng(p).setRadius(v.radius95_m);
      if(data.baseline) {
        const bp=[data.baseline.lat,data.baseline.lon];
        if(!baselineVehicle)baselineVehicle=L.circleMarker(bp,{radius:5,color:'#aab3c0',fillColor:'#374151',fillOpacity:1}).addTo(map).bindTooltip('Unconstrained motion baseline');
        baselineVehicle.setLatLng(bp);
      }
      headingLine.setLatLngs([p,[v.lat+15*Math.sin(h)/111000,v.lon+15*Math.cos(h)/(111000*Math.cos(v.lat*Math.PI/180))]]);
      if(data.sequence!==lastSequence && data.sequence>0) {
        lastSequence=data.sequence;
        if(!Array.isArray(data.trajectory))trail(pathLine,p);
        if(data.baseline && !Array.isArray(data.baseline_trajectory))trail(baselineLine,[data.baseline.lat,data.baseline.lon]);
        if(data.reference)trail(referenceLine,[data.reference.lat,data.reference.lon]);
        particles.clearLayers();for(const xy of data.particles||[])L.circleMarker(xy,{radius:2,stroke:false,fillColor:'#fde047',fillOpacity:.4}).addTo(particles);
        if(checked('follow-map'))map.panTo(p,{animate:false});
      }
      $('reference-error').textContent=Number.isFinite(data.position_error_m)?`Simulated truth: PF ${fmt(data.position_error_m)} m | baseline ${fmt(data.baseline_error_m)} m`:'No timestamp-aligned reference';
      if(referenceSamples.length && Number.isFinite(data.timestamp_s)) {
        let nearest=referenceSamples.reduce((a,b)=>Math.abs(a.t-data.timestamp_s)<Math.abs(b.t-data.timestamp_s)?a:b);
        if(Math.abs(nearest.t-data.timestamp_s)<=1)$('reference-error').textContent=`Approximate reference error: ${fmt(map.distance(p,[nearest.lat,nearest.lon]))} m (sample within 1 s)`;
      }
    }
    if(Array.isArray(data.trajectory)) {
      rawFilterLine.setLatLngs(data.trajectory);
      pathLine.setLatLngs(data.enable_osm && data.road_trail ? data.road_trail.segments : data.trajectory);
    }
    $('trail-status').textContent=data.enable_osm
      ? data.road_trail
        ? `Red trail: ${data.road_trail.status} | ${data.road_trail.corridor_m} m road corridor | ${data.road_trail.rejected_segments} unsupported segments omitted. Gaps are not reconstructed. The marker remains the unmodified estimate.`
        : 'Road-checked trail requires the updated backend and a new live session.'
      : 'OSM OFF: red trail is the unconstrained estimate.';
    if(Array.isArray(data.baseline_trajectory))baselineLine.setLatLngs(data.baseline_trajectory);
    pathLine.bringToFront();
    layerVisible(particles,checked('show-particles'));layerVisible(baselineLine,checked('show-baseline'));
    layerVisible(rawFilterLine,checked('show-raw-filter'));
    layerVisible(referenceLine,checked('show-reference'));layerVisible(gpsLine,checked('show-reference'));
    if(downloadPending){const d=await api('/map/download');if(d.status!=='downloading'){downloadPending=false;if(d.status==='complete')await loadRoads();else showError(d.error);}}
  } catch(error) {$('live-status').textContent='API OFFLINE';}
  setTimeout(poll,500);
}

api('/config').then(c=>{
  map.setView(c.area_center,16);$('source-type').value='arcore';$('map-radius').value=c.area_radius_m;
  $('udp-port').value=c.arcore_udp_port||5005;updateSourceControls();
  if(c.initial_position)setPoint(L.latLng(...c.initial_position));
  if(c.initial_heading_deg!==null)$('heading').value=c.initial_heading_deg;
  loadRoads();
}).catch(showError);
poll();
