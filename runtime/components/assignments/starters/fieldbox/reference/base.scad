include <params.scad>

difference() {
  cube([outer_x, outer_y, base_h]);
  translate([wall_t, wall_t, floor_t])
    cube([outer_x-2*wall_t, outer_y-2*wall_t, base_h-floor_t]);
  translate([outer_x/2-10, 0, 12])
    cube([20, wall_t, 10]);
}
for (p = [[17,17],[outer_x-17,17],[17,outer_y-17],[outer_x-17,outer_y-17]]) {
  translate([p[0], p[1], floor_t])
    difference() {
      cylinder(h=10-floor_t, r=4, $fn=32);
      cylinder(h=10-floor_t, r=1.7, $fn=32);
    }
}
for (p = [[8,8],[outer_x-8,8],[8,outer_y-8],[outer_x-8,outer_y-8]]) {
  translate([p[0], p[1], floor_t])
    difference() {
      cylinder(h=base_h-floor_t, r=4, $fn=32);
      cylinder(h=base_h-floor_t, r=1.4, $fn=32);
    }
}
