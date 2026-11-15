"""Run the FCX copper-hedge case end to end.

  python run.py            full run: simulations, pricing, scenarios -> out/results.pkl, out/FCX_hedge_tables.xlsx,
                           figures and the PDF report (about 6 minutes; needs the data files in data/)
  python run.py --render   only redraw figures and the PDF report from an existing out/results.pkl (seconds)
  python run.py --short    also build the 1.5-page summary (Word + PDF; the PDF export needs Microsoft Word on Windows)
"""
import pickle
import sys

from fcxhedge import OUT, analysis, charts, report


def main(args: list[str]) -> None:
    if "--render" in args:
        with open(OUT / "results.pkl", "rb") as f:
            R = pickle.load(f)
    else:
        R = analysis.run()
    charts.all_figs(R)
    print(report.build(R))
    if "--short" in args:
        from fcxhedge import short
        print(short.build(R))


if __name__ == "__main__":
    main(sys.argv[1:])
