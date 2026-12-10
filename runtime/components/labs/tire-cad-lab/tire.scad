// Operator baseline embodiment of the worker's spoke-ring simulation, mm.
// parameters.scad is generated from the solver. Bore and web thickness are CAD assumptions.
include <parameters.scad>
$fn=144;
view="solid";
module annulus(ro,ri){difference(){circle(r=ro);circle(r=ri);}}
module profile(){union(){
 annulus(R_t+t_tread/2,R_t-t_tread/2);annulus(R_h,bore_radius);
 for(i=[0:N_spokes-1])rotate(i*360/N_spokes)translate([R_h-1,-web/2])square([R_t-t_tread/2-R_h+2,web]);
}}
module solid(){linear_extrude(height=width,center=true)profile();}
if(view=="front")profile();else if(view=="section")projection(cut=true)rotate([90,0,0])solid();else solid();
