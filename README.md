# MUSA 5500 Final Project: A Lift That Works – NYC Subway Elevators Analysis

Leo Leung’s MUSA 5500 final project examines how often New York City subway elevators go out of service, how far riders may need to walk to reach a step-free backup, and where recurring outages merit closer review.

[Visit the project website](https://s3corper.github.io/MUSA-5500-Final-Project-A-Lift-That-Works-NYC-Subway-Elevators-Analysis/) · [Open the Jupyter notebook](notebooks/step_by_step.ipynb)

## Files

- [Notebook](notebooks/step_by_step.ipynb) — Six research questions with saved results, interactive maps, and explanations.
- [Input data](data/raw/) — Cached MTA, Transit Lab, Census, NYC Finance, Furman Center, and OpenStreetMap data used in the notebook.
- [Results](notebooks/question_outputs/) and [case selection tables](outputs/) — Maps, figures, CSV files, and the saved MTA outage snapshot.
- [Website files](docs/) — The HTML, styles, scripts, and exhibits from the project website. Open [docs/index.html](docs/index.html) in a browser after cloning or downloading the repository.

## Run the notebook

From the repository root in a Python environment, run

```shell
python -m pip install -r requirements.txt
python -m jupyter notebook notebooks/step_by_step.ipynb
```

Run the notebook in order. For an offline run, skip the three code cells under **Current observations — official MTA live feed**. The [saved December 9, 2026 outage map](notebooks/question_outputs/mta_live_elevator_status.html) remains available, and Question 6 reads the bundled outage snapshot. Running the live-feed cells refreshes the snapshot and may change the backup routes.

The [OpenLayers assets](notebooks/basemap_assets/) support the offline street maps. The [optional build scripts](scripts/) regenerate the prepared street basemap and walking graph. From the repository root, run `python scripts/build_nyc_street_basemap.py --display-only` to rebuild the display tiles from the bundled street geometry. The walking graph builder requires the [BBBike New York extract](https://download.bbbike.org/osm/bbbike/NewYork/) and the optional `osmium` package.

## Data credits

The notebook documents each dataset, its coverage, and how it is used. The street basemap uses [NYC Planning LION](https://data.cityofnewyork.us/City-Government/LION/2v4z-66xt). The pedestrian graph uses [OpenStreetMap data © OpenStreetMap contributors](https://www.openstreetmap.org/copyright) under the [Open Database License](https://opendatacommons.org/licenses/odbl/1-0/).
