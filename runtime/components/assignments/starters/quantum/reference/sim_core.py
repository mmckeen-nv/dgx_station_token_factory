# sim_core.py -- exact state-vector quantum circuit simulator, Python standard library only.
# Units: amplitudes dimensionless complex; angles radians; probabilities dimensionless;
# entropies in nats; timing in seconds (perf_counter). CPython float64 doubles limit
# relative accuracy to ~1.1e-16 per operation (~4*N*eps accumulation heuristic).
import cmath, math, random, time

EPS = 1.1e-16

def new_state(n):
    """|0...0> as list of complex, dimension 2^n."""
    s = [0j] * (1 << n)
    s[0] = 1.0 + 0j
    return s

def set_basis(s, i, amp=1.0):
    for k in range(len(s)):
        s[k] = 0j
    s[i] = complex(amp)
    return s

def norm2(s):
    return sum(a.real * a.real + a.imag * a.imag for a in s)

def apply_1q(s, n, q, m):
    """Single-qubit gate matrix [[m00,m01],[m10,m11]] on qubit q (q=0 is LSB)."""
    step = 1 << q
    for base in range(0, len(s), step << 1):
        for i in range(base, base + step):
            j = i + step
            a, b = s[i], s[j]
            s[i] = m[0][0] * a + m[0][1] * b
            s[j] = m[1][0] * a + m[1][1] * b

def apply_cx(s, n, c, t):
    """CNOT: control c, target t (bit-indexed from LSB)."""
    if c == t:
        raise ValueError("control == target")
    step = 1 << t
    for i in range(len(s)):
        if (i >> t) & 1:
            continue
        if (i >> c) & 1:
            j = i + step
            s[i], s[j] = s[j], s[i]

def apply_cz(s, n, c, t):
    half = 1 << t
    for i in range(len(s)):
        if ((i >> t) & 1) and ((i >> c) & 1):
            s[i] = -s[i]

def apply_swap(s, n, a, b):
    for i in range(len(s)):
        ia, ib = (i >> a) & 1, (i >> b) & 1
        if ia and not ib:
            j = i - (1 << a) + (1 << b)
            s[i], s[j] = s[j], s[i]

def gate(name, theta=0.0):
    """Standard gate matrices."""
    if name == "H":
        r = math.sqrt(0.5)
        return [[r, r], [r, -r]]
    if name == "X":
        return [[0, 1], [1, 0]]
    if name == "Y":
        return [[0, -1j], [1j, 0]]
    if name == "Z":
        return [[1, 0], [0, -1]]
    if name == "RY":
        c, s = math.cos(theta / 2), math.sin(theta / 2)
        return [[c, -s], [s, c]]
    if name == "RZ":
        return [[cmath.exp(-0.5j * theta), 0], [0, cmath.exp(0.5j * theta)]]
    if name == "P":
        return [[1, 0], [0, cmath.exp(1j * theta)]]
    raise ValueError(name)

def probs(s):
    p = [a.real * a.real + a.imag * a.imag for a in s]
    return p

def probs_marginal(s, n, keep):
    """Marginal distribution over qubits in `keep` (list), big-endian over keep order."""
    out = {}
    for idx, a in enumerate(s):
        key = 0
        for q in keep:
            key = (key << 1) | ((idx >> q) & 1)
        out[key] = out.get(key, 0.0) + a.real * a.real + a.imag * a.imag
    m = len(keep)
    return [out.get(k, 0.0) for k in range(1 << m)]

def reduced_dm(s, n, keep):
    """rho_keep[j,l] = sum_free psi_amb conj(psi_lmb); k = len(keep), big-endian
    over `keep` order (qubits in `keep` -> bits of j, MSB = keep[0])."""
    k = len(keep)
    keepbits = set(keep)
    free = [q for q in range(n) if q not in keepbits]
    # bucket amplitude-groups by keep pattern
    groups = {}  # j -> list of (free-pattern, amp) -> we stream into rho directly
    psi = {}     # j -> dict freebits -> amp
    for idx, a in enumerate(s):
        j = 0
        for pos, q in enumerate(keep):
            j = (j << 1) | ((idx >> q) & 1)
        fb = 0
        for pos, q in enumerate(free):
            if idx & (1 << q):
                fb |= 1 << pos
        psi.setdefault(j, {})[fb] = a
    rho = [[0j] * (1 << k) for _ in range(1 << k)]
    for j in range(1 << k):
        row = psi.get(j)
        if not row:
            continue
        for l in range(1 << k):
            bl = psi.get(l)
            if not bl:
                continue
            small, large = (row, bl) if len(row) <= len(bl) else (bl, row)
            for fb, av in small.items():
                bv = large.get(fb)
                if bv is not None:
                    if j != l:
                        rho[j][l] += av * bv.conjugate() if small is row else bv * av.conjugate()
                    else:
                        rho[j][l] += av * bv.conjugate()
    return rho

def vn_entropy(rho):
    """Von Neumann entropy in nats for a small Hermitian PSD rho (Jacobi eigen)."""
    k = len(rho)
    a = [[complex(x) for x in row] for row in rho]
    for _sweep in range(100):
        off = max((abs(a[p][q]) for p in range(k) for q in range(k) if p != q),
                  default=0.0)
        if off < 1e-13:
            break
        for p in range(k - 1):
            for q in range(p + 1, k):
                apq = a[p][q]
                if apq != 0:
                    r = abs(apq)
                    phi = cmath.phase(apq)
                    tau = (a[q][q].real - a[p][p].real) / (2.0 * r)
                    t = math.copysign(1.0, tau) / (abs(tau) + math.sqrt(1 + tau * tau)) if tau != 0 else 1.0
                    c = 1.0 / math.sqrt(1 + t * t)
                    sn = t * c
                    eip = cmath.exp(1j * phi)   # multiplies U(qp)
                    eim = cmath.exp(-1j * phi)  # multiplies U(pq)
                    # column rotation then row rotation (A <- U^dag A U)
                    for i in range(k):
                        aip, aiq = a[i][p], a[i][q]
                        a[i][p] = c * aip - eim * sn * aiq
                        a[i][q] = eip * sn * aip + c * aiq
                    for j in range(k):
                        apj, aqj = a[p][j], a[q][j]
                        a[p][j] = c * apj - eim * sn * aqj
                        a[q][j] = eip * sn * apj + c * aqj
    eig = sorted(max(a[i][i].real, 0.0) for i in range(k))
    tr = sum(eig)
    if tr <= 0:
        return 0.0
    H = 0.0
    for e in eig:
        if e > 1e-14:
            pv = e / tr
            H -= pv * math.log(pv)
    return H

def _bits(idx, keep, k):
    v = 0
    for pos, q in enumerate(keep):
        if idx & (1 << q):
            v |= 1 << (k - 1 - pos)
    return v

def vn_entropy(rho):
    """Von Neumann entropy in nats via eigenvalues of Hermitian rho (Jacobi)."""
    k = len(rho)
    a = [row[:] for row in rho]
    # Jacobi eigenvalue iteration for Hermitian matrix
    for _ in range(200):
        off = sum(abs(a[i][j]) for i in range(k) for j in range(k) if i != j)
        if off < 1e-14:
            break
        for p in range(k - 1):
            for q in range(p + 1, k):
                if abs(a[p][q]) > 1e-15:
                    theta = 0.5 * cmath.phase(1j * a[p][q].conjugate() * (a[q][q] - a[p][p]) / max(abs(a[p][q]) * 1, 1e-30) * a[p][q])
                    # robust 2x2 rotation: c, s from Givens on (p,q)
                    theta = 0.5 * math.atan2(2 * a[p][q].real, a[p][p].real - a[q][q].real) if a[p][q].imag == 0 else 0.7853981633974483
                    c, s_ = math.cos(theta), math.sin(theta)
                    for i in range(k):
                        aip, aiq = a[i][p], a[i][q]
                        a[i][p] = c * aip - s_ * aiq
                        a[i][q] = s_ * aip + c * aiq
                    for i in range(k):
                        api, aqi = a[p][i], a[q][i]
                        a[p][i] = c * api - s_ * aqi
                        a[q][i] = s_ * api + c * aqi
    eig = sorted(max(a[i][i].real, 0.0) for i in range(k))
    tr = sum(eig)
    if tr <= 0:
        return 0.0
    H = 0.0
    for e in eig:
        if e > 1e-14:
            p = e / tr
            H -= p * math.log(p)
    return H

def sample_measure(s, shots, rng):
    """Sample basis outcomes from |psi|^2 independent shots."""
    p = probs(s)
    cum = []
    t = 0.0
    for v in p:
        t += v
        cum.append(t)
    cum[-1] = 1.0
    out = [0] * len(s)
    for _ in range(shots):
        u = rng.random()
        lo, hi = 0, len(cum) - 1
        while lo < hi:
            mid = (lo + hi) // 2
            if cum[mid] < u:
                lo = mid + 1
            else:
                hi = mid
        out[lo] += 1
    return out

def _revbits(x, n):
    v = 0
    for _ in range(n):
        v = (v << 1) | (x & 1)
        x >>= 1
    return v

def qft(s, n, inverse=False):
    """Exact quantum Fourier transform on the state vector via radix-2
    Cooley-Tukey (index-space FFT with the sign and 1/sqrt(N) scaling of the
    unitary DFT). (F|j>)_k = (1/sqrt(N)) exp(+-2 pi i j k / N), j,k index the
    computational basis with bit q of the index = qubit q (q=0 LSB)."""
    N = 1 << n
    sgn = -1.0 if inverse else 1.0  # exponent sign: F (forward) uses e^{+2 pi i jk / N}
    # bit reversal permutation
    for i in range(N):
        j = _revbits(i, n)
        if j > i:
            s[i], s[j] = s[j], s[i]
    m = 2
    while m <= N:
        half = m >> 1
        ang = sgn * 2.0 * math.pi / m
        for start in range(0, N, m):
            for t in range(half):
                w = cmath.exp(1j * ang * t)
                u = s[start + t]
                b = s[start + t + half] * w
                s[start + t] = u + b
                s[start + t + half] = u - b
        m <<= 1
    r = 1.0 / math.sqrt(N)
    for i in range(N):
        s[i] *= r

def qft_matrix(n):
    """Explicit unitary DFT for cross-check (n small)."""
    N = 1 << n
    return [[cmath.exp(1j * 2 * math.pi * j * k / N) * (N ** -0.5) for k in range(N)]
            for j in range(N)]

# ------------- Grover search primitives (single marked state) -------------

def grover_oracle(s, marked):
    """Phase oracle: negate amplitude of the single marked basis state."""
    s[marked] = -s[marked]

def grover_diffusion(s, n):
    """D = 2|s0><s0| - I with |s0> = H^|0...0>: H^n, negate all but |0>, H^n."""
    hm = sc_g_h()
    for q in range(n):
        apply_1q(s, n, q, hm)
    for i in range(1, len(s)):
        s[i] = -s[i]
    for q in range(n):
        apply_1q(s, n, q, hm)

def sc_g_h():
    r = math.sqrt(0.5)
    return [[r, r], [r, -r]]

def grover_success_prob(s, marked):
    return abs(s[marked]) ** 2 if s[marked] else 0.0

def grover_analytic(N, k):
    """Exact analytic success probability after k Grover iterations on N=2^n
    with one marked state: P_k = sin^2((2k+1) * arcsin(1/sqrt(N)))."""
    theta = math.asin(1.0 / math.sqrt(N))
    return math.sin((2 * k + 1) * theta) ** 2

def grover_run(n, marked, k):
    """Uniform superposition, then k Grover iterations (oracle+diffusion)."""
    s = new_state(n)
    hm = sc_g_h()
    for q in range(n):
        apply_1q(s, n, q, hm)
    for _ in range(k):
        grover_oracle(s, marked)
        grover_diffusion(s, n)
    return s
