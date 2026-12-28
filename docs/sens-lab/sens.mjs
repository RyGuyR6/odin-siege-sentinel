export const yaw=0.005729577951308232;
export const aspects={"4:3":4/3,"16:9":16/9,"16:10":16/10,"5:4":5/4,"21:9":21/9};
const radians=x=>x*Math.PI/180;
const degrees=x=>x*180/Math.PI;
export function positive(v,name){v=Number(v);if(!Number.isFinite(v)||v<=0)throw new Error(name+" must be positive and finite.");return v}
export function cm360(dpi,sens,m=.02){return 914.4/(positive(dpi,"DPI")*positive(sens,"Sensitivity")*yaw*positive(m,"Mouse multiplier")/.02)}
export function convert(dpi,sens,newDpi,m,newM){return positive(dpi,"DPI")*positive(sens,"Sensitivity")*positive(m,"Mouse multiplier")/(positive(newDpi,"New DPI")*positive(newM,"New multiplier"))}
export function horizontalFov(v,a){return degrees(2*Math.atan(Math.tan(radians(v/2))*a))}
export function monitorRatio(v,ads,a,p){const h=Math.tan(radians(v/2))*a,z=Math.tan(radians(ads/2))*a;return p===0?z/h:Math.atan(p*z)/Math.atan(p*h)}
export function measuredGain(hip,ads,ref,m){return positive(hip,"Hipfire cm")/(positive(ads,"ADS cm")*positive(ref,"Reference ADS")*positive(m,"ADS multiplier"))}
export function calculate({dpi,h,v,fov,aspect,m,a,calibration={}}){if(!aspects[aspect]||!(fov>=60&&fov<=90)||!(h>=1&&h<=100)||!(v>=1&&v<=100))throw new Error("Check FOV, aspect and sensitivity sliders.");a=positive(a,"ADS multiplier");const hip=cm360(dpi,h,m),pitch=cm360(dpi,v,m);const rows=[["1.0x",.9],["2.5x",.42]].map(([scope,factor])=>{const ads=fov*factor,neutral=monitorRatio(fov,ads,aspects[aspect],0),g=positive(calibration[scope]??neutral,"Gain");return {scope,visual:neutral/(g*a),edge:monitorRatio(fov,ads,aspects[aspect],1)/(g*a),angular:1/(g*a),visualCm:hip/neutral}});return {hip,pitch,hfov:horizontalFov(fov,aspects[aspect]),rows}}
