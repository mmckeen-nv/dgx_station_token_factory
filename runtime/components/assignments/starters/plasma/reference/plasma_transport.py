"""
plasma_transport.py
1-D diffusion solver for illustrative plasma transport study.
Uses only Python stdlib — no numpy, no scipy.

Models:
  du/dt = D d²u/dx² on [0,L]

Methods:
  explicit FTCS (r = D*dt/dx² must be <=0.5 for stability)
  Crank–Nicolson implicit (Thomas algorithm)

Boundary conditions:
  dirichlet: u[0]=bc_left, u[-1]=bc_right
  neumann: zero flux -> u[0]=u[1], u[-1]=u[-2] (no flux through walls)

This is a simplified demonstration, NOT a validated fusion transport code.
All parameters are illustrative.
"""
import json
import math
import os
import csv
from typing import List, Tuple

L_DEFAULT = 1.0
NX_DEFAULT = 200
D_T_DEFAULT = 1.0
D_N_DEFAULT = 0.3


def make_grid(L: float, nx: int) -> Tuple[List[float], float]:
    dx = L / (nx - 1)
    x = [i * dx for i in range(nx)]
    return x, dx


def thomas(a: List[float], b: List[float], c: List[float], d: List[float]) -> List[float]:
    """Solve Ax = d where A is tridiagonal with sub a, diag b, sup c.
    a[0] unused, c[-1] unused.
    """
    n = len(d)
    c_prime = [0.0] * n
    d_prime = [0.0] * n
    # forward sweep
    c_prime[0] = c[0] / b[0] if b[0] != 0 else 0.0
    d_prime[0] = d[0] / b[0] if b[0] != 0 else 0.0
    for i in range(1, n):
        denom = b[i] - a[i] * c_prime[i-1]
        if denom == 0:
            raise ZeroDivisionError(f"Thomas algorithm zero denominator at {i}")
        c_prime[i] = c[i] / denom if i < n - 1 else 0.0
        d_prime[i] = (d[i] - a[i] * d_prime[i-1]) / denom
    # back substitution
    x = [0.0] * n
    x[-1] = d_prime[-1]
    for i in range(n - 2, -1, -1):
        x[i] = d_prime[i] - c_prime[i] * x[i+1]
    return x


def laplacian(u: List[float], dx: float) -> List[float]:
    n = len(u)
    v = [0.0] * n
    inv_dx2 = 1.0 / (dx * dx)
    for i in range(1, n-1):
        v[i] = (u[i-1] - 2*u[i] + u[i+1]) * inv_dx2
    return v


def apply_boundary(u: List[float], bc_type: str, bc_left=None, bc_right=None):
    """Return copy of u with BC enforced."""
    v = u[:]
    if bc_type == "dirichlet":
        v[0] = bc_left if bc_left is not None else 0.0
        v[-1] = bc_right if bc_right is not None else 0.0
    elif bc_type == "neumann":
        # zero flux: copy neighbor
        v[0] = v[1]
        v[-1] = v[-2]
    else:
        raise ValueError("bc_type must be 'dirichlet' or 'neumann'")
    return v


def explicit_step(u: List[float], D: float, dt: float, dx: float, bc_type: str, bc_left=0.0, bc_right=0.0) -> List[float]:
    r = D * dt / (dx * dx)
    n = len(u)
    v = [0.0] * n
    for i in range(1, n-1):
        v[i] = u[i] + r * (u[i-1] - 2*u[i] + u[i+1])
    # boundaries handled by apply_boundary
    v = apply_boundary(v, bc_type, bc_left, bc_right)
    return v, r


def crank_nicolson_step(u: List[float], D: float, dt: float, dx: float, bc_type: str, bc_left=0.0, bc_right=0.0) -> List[float]:
    r = D * dt / (dx * dx)
    n = len(u)
    # Build RHS = (I + r/2 * L) u
    rhs = [0.0] * n
    # interior
    for i in range(1, n-1):
        rhs[i] = u[i] + (r/2.0) * (u[i-1] - 2*u[i] + u[i+1])
    # boundaries
    if bc_type == "dirichlet":
        rhs[0] = bc_left
        rhs[-1] = bc_right
        # Build matrix A = I - r/2 L
        a = [0.0] * n
        b = [1.0 + r] * n
        c = [0.0] * n
        for i in range(1, n-1):
            a[i] = -r/2.0
            c[i] = -r/2.0
        # first and last rows for Dirichlet
        a[0] = 0.0; b[0] = 1.0; c[0] = 0.0
        a[-1] = 0.0; b[-1] = 1.0; c[-1] = 0.0
        sol = thomas(a, b, c, rhs)
        return sol, r
    else:  # neumann
        # ghost values for RHS to keep zero flux
        rhs[0] = u[0] + (r/2.0) * (u[1] - 2*u[0] + u[1])  # u[-1]=u[1]
        rhs[-1] = u[-1] + (r/2.0) * (u[-2] - 2*u[-1] + u[-2])
        a = [0.0] * n
        b = [1.0 + r] * n
        c = [0.0] * n
        for i in range(1, n-1):
            a[i] = -r/2.0
            c[i] = -r/2.0
        # Neumann rows
        b[0] = 1.0 + r
        c[0] = -r
        a[0] = 0.0
        b[-1] = 1.0 + r
        a[-1] = -r
        c[-1] = 0.0
        sol = thomas(a, b, c, rhs)
        # enforce zero flux after solve
        sol[0] = sol[1]
        sol[-1] = sol[-2]
        return sol, r


def l2_norm(u: List[float], dx: float) -> float:
    s = sum(val*val for val in u)
    return math.sqrt(s * dx)


def total_mass(u: List[float], dx: float) -> float:
    s = sum(u)
    return s * dx


def analytic_sine(x: List[float], t: float, D: float, L: float, amp: float=1.0) -> List[float]:
    k = math.pi / L
    factor = math.exp(-D * k*k * t)
    return [amp * math.sin(k * xi) * factor for xi in x]


def rms_error(u_num: List[float], u_exact: List[float]) -> float:
    n = len(u_num)
    s = sum((a - b)**2 for a, b in zip(u_num, u_exact))
    return math.sqrt(s / n)


def run_experiment_A(L=1.0, nx=200, D=1.0, t_end=0.2, dt=None, save_every=10, method="explicit"):
    """
    Analytic validation: sine mode, Dirichlet BC.
    Returns dict with times, snapshots, energy series, errors.
    """
    x, dx = make_grid(L, nx)
    if dt is None:
        # choose r = 0.4 for stability
        r_target = 0.4
        dt = r_target * dx*dx / D
    times = []
    u_snapshots = []
    energy_num = []
    energy_exact = []
    errors = []
    u = [math.sin(math.pi * xi / L) for xi in x]
    t = 0.0
    step_count = 0
    while t <= t_end + 1e-12:
        # record
        if step_count % save_every == 0:
            times.append(t)
            u_snapshots.append([round(v, 8) for v in u])
            e_num = l2_norm(u, dx)
            e_exact = math.exp(-D * (math.pi/L)**2 * t) * l2_norm([math.sin(math.pi * xi / L) for xi in x], dx)
            energy_num.append(round(e_num, 10))
            energy_exact.append(round(e_exact, 10))
            u_exact = analytic_sine(x, t, D, L)
            errors.append(round(rms_error(u, u_exact), 10))
        # step
        if method == "explicit":
            u, r = explicit_step(u, D, dt, dx, "dirichlet", 0.0, 0.0)
        elif method == "crank":
            u, r = crank_nicolson_step(u, D, dt, dx, "dirichlet", 0.0, 0.0)
        else:
            raise ValueError("method")
        t += dt
        step_count += 1
    return {
        "L": L, "nx": nx, "dx": dx, "D": D, "dt": dt, "t_end": t_end,
        "x": [round(v, 10) for v in x],
        "times": times,
        "u_snapshots": u_snapshots,
        "energy_num": energy_num,
        "energy_exact": energy_exact,
        "rms_errors": errors,
        "method": method
    }


def run_experiment_B(L=1.0, nx=200, D_T=1.0, D_N=0.3, t_end=0.5, dt=None, save_every=20):
    """
    Demonstration with two fields:
      T: heat with Dirichlet walls, Gaussian initial pulse
      n: density with Neumann no-flux, smooth step initial
    Returns dict with snapshots for both fields.
    """
    x, dx = make_grid(L, nx)
    if dt is None:
        # explicit stability limited by max D
        r_target = 0.4
        dt = r_target * dx*dx / max(D_T, D_N)
    # initial conditions
    T = [math.exp(-((xi - L/2)**2) / 0.01) for xi in x]
    n = [0.5 + 0.5 * math.tanh((xi - L/2) / 0.05) for xi in x]
    # normalize n to avoid huge values at boundaries (Neumann will handle)
    times = []
    T_snapshots = []
    n_snapshots = []
    mass_n = []
    heat_total = []
    t = 0.0
    step_count = 0
    while t <= t_end + 1e-12:
        if step_count % save_every == 0:
            times.append(round(t, 8))
            T_snapshots.append([round(v, 8) for v in T])
            n_snapshots.append([round(v, 8) for v in n])
            heat_total.append(round(total_mass(T, dx), 10))
            mass_n.append(round(total_mass(n, dx), 10))
        # step T explicit Dirichlet
        T, _ = explicit_step(T, D_T, dt, dx, "dirichlet", 0.0, 0.0)
        # step n explicit Neumann
        n, _ = explicit_step(n, D_N, dt, dx, "neumann")
        t += dt
        step_count += 1
    return {
        "L": L, "nx": nx, "dx": dx, "D_T": D_T, "D_N": D_N, "dt": dt, "t_end": t_end,
        "x": [round(v, 10) for v in x],
        "times": times,
        "T_snapshots": T_snapshots,
        "n_snapshots": n_snapshots,
        "heat_total": heat_total,
        "mass_n": mass_n,
    }


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, separators=(",", ":"))
    return path


def write_csv(path, header, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    return path


def main():
    base = os.path.abspath(os.path.dirname(__file__))
    # project root is one level up
    root = os.path.abspath(os.path.join(base, ".."))
    data_dir = os.path.join(root, "data")
    # Experiment A - explicit
    expA_exp = run_experiment_A(method="explicit")
    write_json(os.path.join(data_dir, "experiment_A_explicit.json"), expA_exp)
    # Experiment A - Crank Nicolson
    expA_crank = run_experiment_A(method="crank")
    write_json(os.path.join(data_dir, "experiment_A_crank.json"), expA_crank)
    # Energy CSV for explicit
    rows = []
    for t, e_n, e_e in zip(expA_exp["times"], expA_exp["energy_num"], expA_exp["energy_exact"]):
        rows.append([t, e_n, e_e])
    write_csv(os.path.join(data_dir, "energy_A_explicit.csv"), ["time", "energy_num", "energy_exact"], rows)
    # Energy CSV for Crank–Nicolson
    rows_crank = []
    for t, e_n, e_e in zip(expA_crank["times"], expA_crank["energy_num"], expA_crank["energy_exact"]):
        rows_crank.append([t, e_n, e_e])
    write_csv(os.path.join(data_dir, "energy_A_crank.csv"), ["time", "energy_num", "energy_exact"], rows_crank)
    # Experiment B demo
    expB = run_experiment_B()
    write_json(os.path.join(data_dir, "experiment_B.json"), expB)
    # Profiles CSV for last snapshot of B
    nx = expB["nx"]
    x = expB["x"]
    T_last = expB["T_snapshots"][-1]
    n_last = expB["n_snapshots"][-1]
    rows = [[x[i], T_last[i], n_last[i]] for i in range(nx)]
    write_csv(os.path.join(data_dir, "profiles_B_last.csv"), ["x", "T", "n"], rows)
    print("Done. Artifacts written to", data_dir)


if __name__ == "__main__":
    main()
