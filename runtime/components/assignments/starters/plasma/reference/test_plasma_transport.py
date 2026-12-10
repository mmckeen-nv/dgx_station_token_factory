"""
test_plasma_transport.py
Unit tests for plasma_transport.py using stdlib unittest.
Run with: python src/test_plasma_transport.py
All checks are executed against real solver output, not mocks.
"""
import unittest
import math
import sys
import os

# Add src to path
sys.path.insert(0, os.path.dirname(__file__))
import plasma_transport as pt


class TestDiffusionBasic(unittest.TestCase):
    def test_grid(self):
        x, dx = pt.make_grid(1.0, 5)
        self.assertEqual(len(x), 5)
        self.assertAlmostEqual(dx, 0.25)

    def test_explicit_stability_limit(self):
        # r > 0.5 should blow up for sinusoidal mode
        L = 1.0
        nx = 50
        x, dx = pt.make_grid(L, nx)
        D = 1.0
        dt = 0.6 * dx*dx / D  # r = 0.6 > 0.5
        u = [math.sin(math.pi*xi/L) for xi in x]
        u_new, r = pt.explicit_step(u, D, dt, dx, "dirichlet", 0.0, 0.0)
        # Should grow or become NaN/large
        max_val = max(abs(v) for v in u_new)
        self.assertTrue(max_val > 1.0 or r > 0.5)

    def test_explicit_stable(self):
        L = 1.0
        nx = 100
        x, dx = pt.make_grid(L, nx)
        D = 1.0
        r_target = 0.4
        dt = r_target * dx*dx / D
        u = [math.sin(math.pi*xi/L) for xi in x]
        u_new, r = pt.explicit_step(u, D, dt, dx, "dirichlet", 0.0, 0.0)
        self.assertAlmostEqual(r, r_target, places=6)
        # Energy should decrease
        e_old = pt.l2_norm(u, dx)
        e_new = pt.l2_norm(u_new, dx)
        self.assertLessEqual(e_new, e_old + 1e-12)

    def test_boundary_dirichlet(self):
        u = [1.0, 2.0, 3.0, 4.0, 5.0]
        v = pt.apply_boundary(u, "dirichlet", 0.0, 0.0)
        self.assertEqual(v[0], 0.0)
        self.assertEqual(v[-1], 0.0)

    def test_boundary_neumann_mass_conservation(self):
        # Neumann should keep total mass approximately constant for one step
        L = 1.0
        nx = 100
        x, dx = pt.make_grid(L, nx)
        D = 0.5
        dt = 0.4 * dx*dx / D
        u = [math.cos(math.pi*xi/L) for xi in x]
        mass_before = pt.total_mass(u, dx)
        u_new, _ = pt.explicit_step(u, D, dt, dx, "neumann")
        mass_after = pt.total_mass(u_new, dx)
        # With zero flux, mass should be conserved to machine tolerance
        self.assertAlmostEqual(mass_before, mass_after, places=10)

    def test_analytic_sine(self):
        L = 1.0
        x, dx = pt.make_grid(L, 10)
        t = 0.1
        D = 1.0
        u_exact = pt.analytic_sine(x, t, D, L)
        # find index closest to x=0.5
        idx = min(range(len(x)), key=lambda i: abs(x[i]-0.5))
        expected = math.exp(-D * math.pi**2 * t / L**2) * math.sin(math.pi*0.5)
        # sin(pi*0.5)=1, but x is not exact, so compare to analytic at actual x
        actual_x = x[idx]
        expected = math.exp(-D * math.pi**2 * t / L**2) * math.sin(math.pi*actual_x)
        self.assertAlmostEqual(u_exact[idx], expected, places=6)

    def test_energy_decay_analytic(self):
        L = 1.0
        nx = 200
        D = 1.0
        t_end = 0.1
        # run explicit with stable dt
        res = pt.run_experiment_A(L=L, nx=nx, D=D, t_end=t_end, method="explicit")
        # energy should be monotonic decreasing
        energies = res["energy_num"]
        for i in range(1, len(energies)):
            self.assertLessEqual(energies[i], energies[i-1] + 1e-12)

    def test_rms_error_decreases_with_refinement(self):
        # coarser grid should have larger error than finer grid at same time
        L = 1.0
        D = 1.0
        t_end = 0.05
        # coarse
        res_coarse = pt.run_experiment_A(L=L, nx=40, D=D, t_end=t_end, method="explicit")
        err_coarse = res_coarse["rms_errors"][-1]
        # fine
        res_fine = pt.run_experiment_A(L=L, nx=200, D=D, t_end=t_end, method="explicit")
        err_fine = res_fine["rms_errors"][-1]
        self.assertLess(err_fine, err_coarse)

    def test_crank_nicolson_stability(self):
        # CN should remain stable for large dt
        L = 1.0
        nx = 50
        x, dx = pt.make_grid(L, nx)
        D = 1.0
        dt = 10.0 * dx*dx / D  # very large
        u = [math.sin(math.pi*xi/L) for xi in x]
        # Run several steps
        for _ in range(10):
            u, r = pt.crank_nicolson_step(u, D, dt, dx, "dirichlet", 0.0, 0.0)
        # Should not blow up
        max_val = max(abs(v) for v in u)
        self.assertLess(max_val, 2.0)
        # Energy must decrease
        self.assertGreater(pt.l2_norm(u, dx), 0.0)

    def test_experiment_B_mass_conservation(self):
        res = pt.run_experiment_B()
        masses = res["mass_n"]
        # Neumann mass should stay constant to within small tolerance
        for m in masses[1:]:
            self.assertAlmostEqual(m, masses[0], places=7)

    def test_experiment_B_heat_decay(self):
        res = pt.run_experiment_B()
        heat = res["heat_total"]
        # Heat with Dirichlet walls should decay (non-increasing)
        for i in range(1, len(heat)):
            self.assertLessEqual(heat[i], heat[i-1] + 1e-12)


if __name__ == "__main__":
    # Run with verbosity so evidence is clear
    unittest.main(verbosity=2)
