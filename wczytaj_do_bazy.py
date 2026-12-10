import os
import geopandas as gpd
import pandas as pd
from sqlalchemy import create_engine

engine = create_engine(os.getenv("DATABASE_URL"))

gdf = gpd.read_file("atrakcje.geojson")
atrybuty = pd.read_csv("atrakcje_atrybuty.csv")

gdf.to_postgis("atrakcje", engine, if_exists="replace", index=False)
atrybuty.to_sql("atrakcje_atrybuty", engine, if_exists="replace", index=False)