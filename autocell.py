"""
auto_cell.py  -  build the metasurface unit cell in CST from Python, run it for
several patch sizes, read the S-parameters back and plot them.
 
Run from the folder you want the output in:   python auto_cell.py
 
What it needs
  * CST Studio Suite 2025 (licensed) and its Python package (cst-studio-suite-link)
    installed in the SAME Python environment you run this from.
  * numpy and matplotlib   (scikit-rf is optional, only for the manual comparison)
 
Every CST call below follows the CST Python API as I know it. If one call errors,
the script prints which step failed. Fixes are listed in the notes at the bottom.
"""
import os
import csv
import numpy as np
import matplotlib.pyplot as plt
import cst.interface
import cst.results
 
# ----------------------------------------------------------------- settings
P = 20.0                        # period (mm)
H = 1.6                         # substrate height (mm)
T = 0.035                       # metal thickness (mm)
A_VALUES = [12.0, 14.0, 16.0]   # patch sides to sweep (mm)
F_MIN, F_MAX = 2.0, 8.0         # GHz
WORKDIR = os.path.abspath("auto_cst")
RESULT_ITEM = r"1D Results\S-Parameters\SZmax(1),Zmax(1)"   # check name in the CST tree
MANUAL_TOUCHSTONE = "unit_cell.s2p"                          # optional comparison file
os.makedirs(WORKDIR, exist_ok=True)
 
 
# ------------------------------------------------------------- VBA blocks
def load(name, default):
    """Use vba/<name>.txt if it exists (copied from CST's History List), else the default."""
    path = os.path.join("vba", name + ".txt")
    if os.path.exists(path):
        print(f"   using your own vba/{name}.txt")
        return open(path, encoding="utf-8").read()
    return default
 
 
def brick(name, material, x, y, z):
    return f'''With Brick
    .Reset
    .Name "{name}"
    .Component "component1"
    .Material "{material}"
    .Xrange "{x[0]}", "{x[1]}"
    .Yrange "{y[0]}", "{y[1]}"
    .Zrange "{z[0]}", "{z[1]}"
    .Create
End With'''
 
 
UNITS = '''With Units
    .Geometry "mm"
    .Frequency "GHz"
    .Time "ns"
End With'''
 
FR4 = '''With Material
    .Reset
    .Name "FR4"
    .Type "Normal"
    .Epsilon "4.4"
    .Mu "1.0"
    .TanD "0.02"
    .TanDFreq "5"
    .TanDGiven "True"
    .TanDModel "ConstTanD"
    .Colour "0.5", "0.5", "0.5"
    .Create
End With'''
 
SOLVER = f'''ChangeSolverType "HF Frequency Domain"
With Solver
    .FrequencyRange "{F_MIN}", "{F_MAX}"
End With'''
 
BOUNDARY = '''With Boundary
    .Xmin "unit cell"
    .Xmax "unit cell"
    .Ymin "unit cell"
    .Ymax "unit cell"
    .Zmin "electric"
    .Zmax "expanded open"
End With'''
 
FLOQUET = '''With FloquetPort
    .Reset
    .SetDialogTheta "0"
    .SetDialogPhi "0"
    .Port "Zmax"
    .SetNumberOfModesConsidered "2"
    .SetDistanceToReferencePlane "0.0"
End With'''
 
FDSOLVER = '''With FDSolver
    .Reset
    .Stimulation "List", "List"
    .ResetExcitationList
    .AddToExcitationList "Zmax", "TE(0,0);TM(0,0)"
    .MeshAdaptionTet "True"
End With'''
 
 
def step(model, caption, vba):
    try:
        model.add_to_history(caption, vba)
    except Exception as exc:
        raise RuntimeError(
            f"CST rejected the step '{caption}'. Copy the same entry from the History List "
            f"of your working unit_cell.cst into vba/{caption}.txt and run again. ({exc})")
 
 
# --------------------------------------------------------------- one run
def run_case(de, a):
    """Build the unit cell for patch side a, solve it, return frequency (GHz) and complex S."""
    print(f"\n=== a = {a} mm ===")
    prj = de.new_mws()
    m = prj.model3d
    h = P / 2
    step(m, "units", load("units", UNITS))
    step(m, "solver", load("solver", SOLVER))
    step(m, "material", load("material", FR4))
    step(m, "component", 'Component.New "component1"')
    step(m, "ground", brick("ground", "PEC", (-h, h), (-h, h), (-T, 0)))
    step(m, "substrate", brick("substrate", "FR4", (-h, h), (-h, h), (0, H)))
    step(m, "patch", brick("patch", "PEC", (-a / 2, a / 2), (-a / 2, a / 2), (H, H + T)))
    step(m, "boundary", load("boundary", BOUNDARY))
    step(m, "floquet", load("floquet", FLOQUET))
    step(m, "fdsolver", load("fdsolver", FDSOLVER))
 
    path = os.path.join(WORKDIR, f"cell_a{int(a)}.cst")
    prj.save(path)
    print("   solving (this can take several minutes) ...")
    m.run_solver()
    prj.save(path)
 
    res = cst.results.ProjectFile(path, allow_interactive=True)
    item = res.get_3d().get_result_item(RESULT_ITEM)
    f = np.array(item.get_xdata(), dtype=float)
    s = np.array(item.get_ydata())
    prj.close()
    return f, s
 
 
# ------------------------------------------------------------------ main
def main():
    de = cst.interface.DesignEnvironment.new()
    data = {}
    try:
        for a in A_VALUES:
            data[a] = run_case(de, a)
    finally:
        de.close()
 
    # --- save the numbers and print the summary
    rows = []
    print("\n patch side a | resonance (GHz) | minimum |S| (dB)")
    for a, (f, s) in data.items():
        mag = 20 * np.log10(np.abs(s))
        i = int(np.argmin(mag))
        print(f"   {a:5.1f} mm   |   {f[i]:7.3f}      |   {mag[i]:6.2f}")
        for fi, si in zip(f, s):
            rows.append([a, fi, 20 * np.log10(abs(si)), np.degrees(np.angle(si))])
    with open("sweep_results.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["a_mm", "f_GHz", "mag_dB", "phase_deg"])
        w.writerows(rows)
 
    # --- plots
    plt.figure(figsize=(8, 4))
    for a, (f, s) in data.items():
        plt.plot(f, 20 * np.log10(np.abs(s)), label=f"a = {a:g} mm")
    plt.xlabel("Frequency (GHz)"); plt.ylabel("|S| (dB)")
    plt.title("Co-polarized Floquet reflection (Python-driven CST)")
    plt.legend(); plt.grid(True)
    plt.savefig("s11_sweep_python.png", dpi=300, bbox_inches="tight")
 
    plt.figure(figsize=(8, 4))
    for a, (f, s) in data.items():
        plt.plot(f, np.degrees(np.angle(s)), label=f"a = {a:g} mm")
    plt.xlabel("Frequency (GHz)"); plt.ylabel("Phase (deg)")
    plt.legend(); plt.grid(True)
    plt.savefig("phase_sweep_python.png", dpi=300, bbox_inches="tight")
 
    # --- optional comparison of a = 14 mm with the manual CST result
    if os.path.exists(MANUAL_TOUCHSTONE) and 14.0 in data:
        import skrf as rf
        net = rf.Network(MANUAL_TOUCHSTONE)
        fm = net.f / 1e9
        mm = 20 * np.log10(np.abs(net.s[:, 0, 0]))
        f, s = data[14.0]
        fs = f[int(np.argmin(np.abs(s)))]
        print(f"\n manual a=14: resonance {fm[int(np.argmin(mm))]:.3f} GHz, "
              f"scripted a=14: {fs:.3f} GHz, difference "
              f"{abs(fm[int(np.argmin(mm))] - fs) * 1000:.0f} MHz")
    print("\nDone. Files: sweep_results.csv, s11_sweep_python.png, phase_sweep_python.png")
 
 
if __name__ == "__main__":
    main()
 
# ------------------------------------------------------------------ notes
# * 'import cst.interface' fails  -> install CST's package into this environment
#   (CST help, search "Python Libraries"), then run from that environment.
# * A step is rejected ("CST rejected the step ...") -> open unit_cell.cst, open the
#   History List, double-click the matching entry (for example "define boundaries" or
#   "define Floquet port boundaries"), copy its code into vba/<step>.txt
#   (units, solver, material, boundary, floquet, fdsolver) and rerun. The script then
#   uses your exact code instead of mine.
# * Result not found -> in CST open 1D Results > S-Parameters, and copy the exact curve
#   name into RESULT_ITEM above.
# * Solver dialog pops up or CST hangs -> close it, then rerun with fewer A_VALUES first.
 