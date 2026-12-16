# Warehouse Robotics

Write planner.cpp using C++17, standard library only. Minimize makespan against round robin. Read stdin integer N then N lines of four integers: order_id aisle quantity due_time. Print exactly N lines of two integers: order_id robot_id. Use each order once. Robots numbered 0 to 3. Each has its own lane, returns to the shared junction, pays a 26s recharge when 64m depleted. Distance is 2*aisle+4 m, 1 m/s plus two seconds per item. Gate headway 2s, one packer 2+quantity seconds. Inspect warehouse() for exact replay. The runner compiles your source and enforces inventory and collision checks.

Use the run ID and benchmark commands supplied by your supervisor. Run the baseline, execute your own proposal, check the matched trials, and publish only measured results.
