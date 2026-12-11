"""Autopilot -> AutoDock handover exactly as in game: the policy must dock first time, without contact."""
import ctypes as C, pathlib, sys
import numpy as np, torch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "AICompanion" / "autodock"))
import autodock as a

lib = a.lib
lib.ibe_reset.argtypes = [C.c_void_p, C.c_void_p]
lib.ibe_bot.argtypes = [C.c_void_p, C.POINTER(a.Input)]
lib.ibe_step.argtypes = [C.c_void_p, C.POINTER(a.Input), C.c_double]
lib.ibe_command.argtypes = [C.c_void_p, C.c_int, C.c_void_p, C.c_int]
net, failed = a.load("ppo"), 0
for rng in (48, 45, 40, 35, 28, 20, 12, 8):
    sim, obs, cmd, done = C.create_string_buffer(a.SIZE), np.zeros(19, np.float32), a.Input(), C.c_int()
    lib.ibe_reset(sim, None)
    for _ in range(60 * 400):
        lib.ibe_rl_observe(sim, obs.ctypes.data)
        if 0 < obs[17] * 35 < rng:
            break
        lib.ibe_bot(sim, C.byref(cmd))
        lib.ibe_step(sim, C.byref(cmd), 1 / 60)
    accepted = lib.ibe_command(sim, 13, None, 0) & 1
    for t in range(600):
        lib.ibe_rl_observe(sim, obs.ctypes.data)
        with torch.no_grad():
            action = np.ascontiguousarray(net(torch.from_numpy(obs[None]))[0].numpy(), np.float32)
        lib.ibe_rl_step(sim, action.ctypes.data, C.byref(done))
        if done.value:
            break
    ok = accepted and done.value == 1
    failed += not ok
    print(f"handover at {rng:2d} m: {'docked' if ok else 'FAILED'} after {t * 0.25:.1f} s")
sys.exit(1 if failed else 0)
