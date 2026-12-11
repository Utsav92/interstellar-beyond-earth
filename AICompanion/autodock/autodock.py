"""AutoDock: train PPO / SAC docking policies on the shared C++ physics core.

  python autodock.py ppo  [--steps N]
  python autodock.py sac  [--steps N]
  python autodock.py eval            # PPO, SAC and PD guidance on identical seeds
  python autodock.py export          # PPO actor -> Core ML, with agreement check
"""
import argparse, ctypes as C, json, math, pathlib, random, time

import numpy as np
import torch
import torch.nn as nn

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = pathlib.Path(__file__).resolve().parent / "results"
OUT.mkdir(exist_ok=True)
NOBS, NACT, MAX_DECISIONS = 19, 6, 600   # 600 decisions = 150 s
torch.set_num_threads(4)


class Vec3(C.Structure):
    _fields_ = [("x", C.c_double), ("y", C.c_double), ("z", C.c_double)]


class Input(C.Structure):
    _fields_ = [("translate", Vec3), ("rotate", Vec3), ("throttle", C.c_double), ("interact", C.c_int32)]


lib = C.CDLL(str(ROOT / "build" / "libibe.dylib"))
lib.ibe_save_size.restype = C.c_int
lib.ibe_rl_reset.argtypes = [C.c_void_p, C.c_uint64, C.c_double]
lib.ibe_rl_observe.argtypes = [C.c_void_p, C.c_void_p]
lib.ibe_rl_step.argtypes = [C.c_void_p, C.c_void_p, C.POINTER(C.c_int)]
lib.ibe_rl_step.restype = C.c_float
lib.ibe_guidance.argtypes = [C.c_void_p, C.POINTER(Input)]
SIZE = lib.ibe_save_size()


class Envs:
    def __init__(self, n, seed=0):
        self.n, self.seed, self.difficulty = n, seed, 0.05
        self.sim = [C.create_string_buffer(SIZE) for _ in range(n)]
        self.obs = np.zeros((n, NOBS), np.float32)
        self.t = np.zeros(n, int)
        self.recent = []
        for i in range(n):
            self.reset(i)

    def reset(self, i):
        self.seed += 1
        lib.ibe_rl_reset(self.sim[i], self.seed, self.difficulty * random.uniform(0.5, 1.0))
        lib.ibe_rl_observe(self.sim[i], self.obs[i].ctypes.data)
        self.t[i] = 0

    def step(self, actions):
        actions = np.ascontiguousarray(np.clip(actions, -1, 1), np.float32)
        rew = np.zeros(self.n, np.float32)
        term = np.zeros(self.n, np.float32)
        trunc = np.zeros(self.n, np.float32)
        final = np.zeros_like(self.obs)
        done = C.c_int()
        for i in range(self.n):
            rew[i] = lib.ibe_rl_step(self.sim[i], actions[i].ctypes.data, C.byref(done))
            lib.ibe_rl_observe(self.sim[i], self.obs[i].ctypes.data)
            final[i] = self.obs[i]
            self.t[i] += 1
            term[i] = done.value != 0
            trunc[i] = done.value == 0 and self.t[i] >= MAX_DECISIONS
            if term[i] or trunc[i]:
                self.recent.append(done.value == 1)
                self.reset(i)
        # curriculum: widen the start envelope once the current one is mastered
        if len(self.recent) >= 200:
            if np.mean(self.recent) > 0.8:
                self.difficulty = min(1.0, self.difficulty + 0.05)
            self.recent = self.recent[-50:]
        return self.obs.copy(), rew, term, trunc, final


def mlp(i, o, h=128, act=nn.Tanh):
    return nn.Sequential(nn.Linear(i, h), act(), nn.Linear(h, h), act(), nn.Linear(h, o))


class PPOActor(nn.Module):
    def __init__(self):
        super().__init__()
        self.net = mlp(NOBS, NACT)
        with torch.no_grad():
            self.net[-1].weight *= 0.05
            self.net[-1].bias *= 0
        self.log_std = nn.Parameter(torch.full((NACT,), -0.9))

    def forward(self, x):            # deterministic action, what gets exported
        return torch.clamp(self.net(x), -1, 1)


def train_ppo(steps):
    torch.manual_seed(0); random.seed(0); np.random.seed(0)
    n, T = 128, 128
    env = Envs(n)
    actor, critic = PPOActor(), mlp(NOBS, 1)
    opt = torch.optim.Adam(list(actor.parameters()) + list(critic.parameters()), lr=7e-4)
    obs = torch.from_numpy(env.obs.copy())
    log, start, best = [], time.time(), -1.0
    updates = steps // (n * T)
    for u in range(updates):
        frac = 1 - u / updates
        for g in opt.param_groups:
            g["lr"] = 7e-4 * (0.1 + 0.9 * frac)
        B = {k: [] for k in ("o", "a", "lp", "v", "r", "d")}
        for _ in range(T):
            with torch.no_grad():
                dist = torch.distributions.Normal(actor.net(obs), actor.log_std.exp())
                a = dist.sample()
                lp = dist.log_prob(a).sum(-1)
                v = critic(obs).squeeze(-1)
            o2, r, term, trunc, final = env.step(a.numpy())
            r = torch.from_numpy(r)
            if trunc.any():   # bootstrap time-outs
                with torch.no_grad():
                    r = r + 0.995 * critic(torch.from_numpy(final)).squeeze(-1) * torch.from_numpy(trunc)
            for k, x in zip(B, (obs, a, lp, v, r, torch.from_numpy(np.maximum(term, trunc)))):
                B[k].append(x)
            obs = torch.from_numpy(o2)
        B = {k: torch.stack(v) for k, v in B.items()}
        with torch.no_grad():
            next_v = critic(obs).squeeze(-1)
        adv = torch.zeros(n)
        advs = torch.zeros(T, n)
        for t in reversed(range(T)):
            live = 1 - B["d"][t]
            delta = B["r"][t] + 0.995 * next_v * live - B["v"][t]
            adv = delta + 0.995 * 0.95 * live * adv
            advs[t] = adv
            next_v = B["v"][t]
        ret = (advs + B["v"]).reshape(-1)
        O, A, LP, ADV = B["o"].reshape(-1, NOBS), B["a"].reshape(-1, NACT), B["lp"].reshape(-1), advs.reshape(-1)
        ADV = (ADV - ADV.mean()) / (ADV.std() + 1e-6)
        for _ in range(6):
            for idx in torch.randperm(len(O)).split(1024):
                dist = torch.distributions.Normal(actor.net(O[idx]), actor.log_std.exp())
                ratio = (dist.log_prob(A[idx]).sum(-1) - LP[idx]).exp()
                pl = -torch.min(ratio * ADV[idx], ratio.clamp(0.8, 1.2) * ADV[idx]).mean()
                vl = (critic(O[idx]).squeeze(-1) - ret[idx]).pow(2).mean()
                loss = pl + 0.5 * vl - 0.002 * dist.entropy().sum(-1).mean()
                opt.zero_grad(); loss.backward()
                nn.utils.clip_grad_norm_(actor.parameters(), 0.5)
                nn.utils.clip_grad_norm_(critic.parameters(), 0.5)
                opt.step()
            with torch.no_grad():
                actor.log_std.clamp_(-2.3, 0.0)
        if u % 10 == 0 or u == updates - 1:
            m = evaluate(actor, episodes=100, seed0=5_000_000, difficulty=env.difficulty)
            full = evaluate(actor, episodes=100, seed0=6_000_000, difficulty=1.0)
            row = dict(step=(u + 1) * n * T, difficulty=round(env.difficulty, 2), success=m["success"],
                       success_full=full["success"], reward_mean=float(B["r"].mean()),
                       value_loss=float(vl), seconds=round(time.time() - start, 1))
            log.append(row); print(row, flush=True)
            (OUT / "ppo_log.json").write_text(json.dumps(log))
            if full["success"] >= best:
                best = full["success"]
                torch.save(actor.state_dict(), OUT / "ppo_actor.pt")


class SACActor(nn.Module):
    def __init__(self):
        super().__init__()
        self.body = nn.Sequential(nn.Linear(NOBS, 128), nn.ReLU(), nn.Linear(128, 128), nn.ReLU())
        self.mu, self.ls = nn.Linear(128, NACT), nn.Linear(128, NACT)

    def sample(self, x):
        h = self.body(x)
        mu, std = self.mu(h), self.ls(h).clamp(-4, 0.5).exp()
        z = mu + std * torch.randn_like(mu)
        a = torch.tanh(z)
        lp = (torch.distributions.Normal(mu, std).log_prob(z) - torch.log(1 - a * a + 1e-6)).sum(-1)
        return a, lp

    def forward(self, x):
        return torch.tanh(self.mu(self.body(x)))


def train_sac(steps):
    torch.manual_seed(1); random.seed(1); np.random.seed(1)
    n, cap, batch = 16, 500_000, 256
    env = Envs(n, seed=10_000_000)
    actor = SACActor()
    q = nn.ModuleList([mlp(NOBS + NACT, 1, act=nn.ReLU) for _ in range(2)])
    qt = nn.ModuleList([mlp(NOBS + NACT, 1, act=nn.ReLU) for _ in range(2)])
    qt.load_state_dict(q.state_dict())
    log_alpha = torch.tensor(math.log(0.05), requires_grad=True)
    oa = torch.optim.Adam(actor.parameters(), lr=3e-4)
    oq = torch.optim.Adam(q.parameters(), lr=3e-4)
    ol = torch.optim.Adam([log_alpha], lr=3e-4)
    S = torch.zeros(cap, NOBS); A = torch.zeros(cap, NACT); R = torch.zeros(cap)
    S2 = torch.zeros(cap, NOBS); D = torch.zeros(cap)
    ptr = size = 0
    obs = env.obs.copy()
    log, start, best = [], time.time(), -1.0
    for it in range(steps // n):
        if size < 5000:
            a = np.random.uniform(-1, 1, (n, NACT)).astype(np.float32)
        else:
            with torch.no_grad():
                a = actor.sample(torch.from_numpy(obs))[0].numpy()
        o2, r, term, trunc, final = env.step(a)
        idx = torch.arange(ptr, ptr + n) % cap
        S[idx] = torch.from_numpy(obs); A[idx] = torch.from_numpy(a); R[idx] = torch.from_numpy(r)
        S2[idx] = torch.from_numpy(final); D[idx] = torch.from_numpy(term)
        ptr = (ptr + n) % cap; size = min(cap, size + n); obs = o2
        if size >= 5000:
            for _ in range(2):
                j = torch.randint(size, (batch,))
                with torch.no_grad():
                    a2, lp2 = actor.sample(S2[j])
                    x2 = torch.cat([S2[j], a2], 1)
                    target = R[j] + 0.995 * (1 - D[j]) * (
                        torch.min(qt[0](x2), qt[1](x2)).squeeze(-1) - log_alpha.exp() * lp2)
                x = torch.cat([S[j], A[j]], 1)
                ql = sum(((net(x).squeeze(-1) - target) ** 2).mean() for net in q)
                oq.zero_grad(); ql.backward(); oq.step()
                a1, lp = actor.sample(S[j])
                x1 = torch.cat([S[j], a1], 1)
                al = (log_alpha.exp().detach() * lp - torch.min(q[0](x1), q[1](x1)).squeeze(-1)).mean()
                oa.zero_grad(); al.backward(); oa.step()
                la = -(log_alpha * (lp.detach() - NACT)).mean()
                ol.zero_grad(); la.backward(); ol.step()
                with torch.no_grad():
                    for p, pt in zip(q.parameters(), qt.parameters()):
                        pt.mul_(0.995).add_(0.005 * p)
        if it % 2500 == 2499 or it == steps // n - 1:
            m = evaluate(actor, episodes=100, seed0=5_000_000, difficulty=env.difficulty)
            full = evaluate(actor, episodes=100, seed0=6_000_000, difficulty=1.0)
            row = dict(step=(it + 1) * n, difficulty=round(env.difficulty, 2), success=m["success"],
                       success_full=full["success"], seconds=round(time.time() - start, 1))
            log.append(row); print(row, flush=True)
            (OUT / "sac_log.json").write_text(json.dumps(log))
            if full["success"] >= best:
                best = full["success"]
                torch.save(actor.state_dict(), OUT / "sac_actor.pt")


def pd_policy(env):
    out = np.zeros((env.n, NACT), np.float32)
    cmd = Input()
    for i in range(env.n):
        lib.ibe_guidance(env.sim[i], C.byref(cmd))
        out[i] = (cmd.translate.x, cmd.translate.y, cmd.translate.z, cmd.rotate.x, cmd.rotate.y, cmd.rotate.z)
    return out


def evaluate(policy, episodes=500, seed0=9_000_000, difficulty=1.0):
    """policy: torch module, or None for the PD guidance baseline. Fixed seeds."""
    sim = C.create_string_buffer(SIZE)
    env = Envs.__new__(Envs)
    env.n = episodes
    env.sim = [C.create_string_buffer(SIZE) for _ in range(episodes)]
    del sim
    obs = np.zeros((episodes, NOBS), np.float32)
    for i in range(episodes):
        lib.ibe_rl_reset(env.sim[i], seed0 + i, difficulty)
        lib.ibe_rl_observe(env.sim[i], obs[i].ctypes.data)
    result = np.zeros(episodes, int)            # 0 running/timeout, 1 docked, 2 crashed/rejected
    t_end = np.full(episodes, MAX_DECISIONS)
    fuel, angle, offset = np.zeros(episodes), np.zeros(episodes), np.zeros(episodes)
    done = C.c_int()
    for t in range(MAX_DECISIONS):
        live = np.flatnonzero(result == 0)
        if not len(live):
            break
        if policy is None:
            acts = pd_policy(env)
        else:
            with torch.no_grad():
                acts = policy(torch.from_numpy(obs)).numpy()
        acts = np.ascontiguousarray(np.clip(acts, -1, 1), np.float32)
        for i in live:
            angle[i] = math.degrees(np.linalg.norm(obs[i, 9:12] * 0.2))
            offset[i] = math.hypot(obs[i, 0] * 5, obs[i, 1] * 5)
            lib.ibe_rl_step(env.sim[i], acts[i].ctypes.data, C.byref(done))
            lib.ibe_rl_observe(env.sim[i], obs[i].ctypes.data)
            fuel[i] = (1 - obs[i, 18]) * 120
            if done.value:
                result[i], t_end[i] = done.value, t + 1
    ok = result == 1
    mean = lambda x: float(x[ok].mean()) if ok.any() else None
    return dict(episodes=episodes, success=float(ok.mean()), crash_or_reject=float((result == 2).mean()),
                timeout=float((result == 0).mean()), fuel_kg=mean(fuel), seconds_to_dock=mean(t_end * 0.25),
                final_angle_deg=mean(angle), final_offset_m=mean(offset))


def load(kind):
    net = PPOActor() if kind == "ppo" else SACActor()
    net.load_state_dict(torch.load(OUT / f"{kind}_actor.pt", weights_only=True))
    return net.eval()


def run_eval():
    report = {"note": "500 held-out seeds at full difficulty (start about 28-52 m, +/-5 m lateral, +/-10 deg, up to 0.9 m/s closing). Simulation only.",
              "pd_guidance": evaluate(None)}
    for kind in ("ppo", "sac"):
        if (OUT / f"{kind}_actor.pt").exists():
            report[kind] = evaluate(load(kind))
    (OUT / "evaluation.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


def export():
    import coremltools as ct
    actor = load("ppo")
    example = torch.zeros(1, NOBS)
    traced = torch.jit.trace(actor, example)
    out = {}
    for name, precision in (("fp16", ct.precision.FLOAT16), ("fp32", ct.precision.FLOAT32)):
        model = ct.convert(traced, inputs=[ct.TensorType("obs", shape=(1, NOBS), dtype=np.float32)],
                           outputs=[ct.TensorType("action")], convert_to="mlprogram",
                           compute_precision=precision, minimum_deployment_target=ct.target.iOS17)
        model.short_description = "AutoDock PPO docking policy (simulation only)"
        path = OUT / (f"AutoDockPolicy.mlpackage" if name == "fp16" else "AutoDockPolicy_fp32.mlpackage")
        model.save(str(path))
        rng = np.random.default_rng(0)
        errs = []
        for _ in range(300):
            x = rng.uniform(-1, 1, (1, NOBS)).astype(np.float32)
            with torch.no_grad():
                errs.append(np.abs(model.predict({"obs": x})["action"] - actor(torch.from_numpy(x)).numpy()).max())
        t0 = time.perf_counter()
        for _ in range(500):
            model.predict({"obs": x})
        latency = (time.perf_counter() - t0) / 500 * 1000
        size = sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
        out[name] = dict(max_abs_diff=float(max(errs)), latency_ms=round(latency, 4), bytes=size)
    x = torch.zeros(1, NOBS)
    for dev in ("cpu", "mps"):
        if dev == "mps" and not torch.backends.mps.is_available():
            continue
        net, xd = load("ppo").to(dev), x.to(dev)
        t0 = time.perf_counter()
        for _ in range(500):
            with torch.no_grad():
                net(xd).cpu()
        out[f"torch_{dev}_latency_ms"] = round((time.perf_counter() - t0) / 500 * 1000, 4)
    out["parameters"] = sum(p.numel() for p in actor.net.parameters())
    (OUT / "export.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["ppo", "sac", "eval", "export"])
    ap.add_argument("--steps", type=int)
    args = ap.parse_args()
    if args.cmd == "ppo":
        train_ppo(args.steps or 6_000_000)
    elif args.cmd == "sac":
        train_sac(args.steps or 400_000)
    elif args.cmd == "eval":
        run_eval()
    else:
        export()
