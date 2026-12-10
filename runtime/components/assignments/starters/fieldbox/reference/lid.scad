include <params.scad>

difference() {
  translate([0,0,35]) cube([outer_x, outer_y, 3]);
  for (i=[0:4]) {
    translate([20+i*20, outer_y/2-2, 35]) cube([10,4,3]);
  }
}
// lip
translate([3.3, 3.3, 32]) difference() {
  cube([outer_x-6.6, outer_y-6.6, 3]);
  translate([1.6,1.6,0]) cube([outer_x-6.6-3.2, outer_y-6.6-3.2, 3]);
}
// clearance holes for screws
for (p = [[8,8],[outer_x-8,8],[8,outer_y-8],[outer_x-8,outer_y-8]]) {
  translate([p[0], p[1], 32]) cylinder(h=6, r=1.7, $fn=32);
}
// ventilation slots cut above
