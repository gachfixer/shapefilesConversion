#!/usr/bin/env python3
"""
shp_to_sql.py
-------------
Convert an ESRI Shapefile to a PostGIS-compatible .sql file containing
CREATE TABLE and INSERT statements.

Geometry is reprojected to WGS84 (EPSG:4326) — decimal degrees.

Usage
-----
    python shp_to_sql.py <path/to/file.shp> [options]

Options
-------
    --table   TABLE    Override the table name  (default: derived from filename)
    --schema  SCHEMA   Target schema            (default: public)
    --output  FILE     Output .sql path         (default: same dir as .shp)
    --drop             Prepend DROP TABLE IF EXISTS before CREATE TABLE

Examples
--------
    python shp_to_sql.py "Manhole.shp"
    python shp_to_sql.py "Kakamega Town Sewer.shp" --schema sewer --drop
    python shp_to_sql.py "Manhole.shp" --table manholes --output C:/output/manholes.sql
"""

import argparse
import os
import sys
import re

import shapefile          # pyshp
from pyproj import CRS, Transformer


# ---------------------------------------------------------------------------
# DBF field type → PostgreSQL column type
# ---------------------------------------------------------------------------
def dbf_field_to_pg_type(field_type: str, length: int, decimal: int) -> str:
    if field_type == "C":
        return f"VARCHAR({length})"
    if field_type == "N":
        if decimal > 0:
            return "NUMERIC"
        return "BIGINT" if length >= 10 else "INTEGER"
    if field_type == "F":
        return "DOUBLE PRECISION"
    if field_type == "D":
        return "DATE"
    if field_type == "L":
        return "BOOLEAN"
    return "TEXT"


# ---------------------------------------------------------------------------
# Safe SQL string literal
# ---------------------------------------------------------------------------
def sql_literal(value) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)):
        return str(value)
    return "'" + str(value).replace("'", "''") + "'"


# ---------------------------------------------------------------------------
# Reproject a list of (x, y) pairs
# ---------------------------------------------------------------------------
def reproject_points(points, transformer):
    return [transformer.transform(x, y) for x, y in points]


# ---------------------------------------------------------------------------
# Build WKT from a shapefile shape record
# ---------------------------------------------------------------------------
def shape_to_wkt(shape, transformer) -> str | None:
    stype = shape.shapeType % 10  # strip Z/M variants (11→1, 13→3, 15→5 …)

    if stype == 1:  # Point
        x, y = transformer.transform(shape.points[0][0], shape.points[0][1])
        return f"POINT({x:.8f} {y:.8f})"

    if stype == 3:  # PolyLine → LINESTRING / MULTILINESTRING
        parts = list(shape.parts) + [len(shape.points)]
        rings = []
        for i in range(len(shape.parts)):
            pts = reproject_points(shape.points[parts[i]:parts[i + 1]], transformer)
            coords = ", ".join(f"{x:.8f} {y:.8f}" for x, y in pts)
            rings.append(f"({coords})")
        if len(rings) == 1:
            return f"LINESTRING{rings[0]}"
        return f"MULTILINESTRING({', '.join(rings)})"

    if stype == 5:  # Polygon → POLYGON / MULTIPOLYGON
        parts = list(shape.parts) + [len(shape.points)]
        rings = []
        for i in range(len(shape.parts)):
            pts = reproject_points(shape.points[parts[i]:parts[i + 1]], transformer)
            coords = ", ".join(f"{x:.8f} {y:.8f}" for x, y in pts)
            rings.append(f"({coords})")
        if len(rings) == 1:
            return f"POLYGON({rings[0]})"
        return f"MULTIPOLYGON(({', '.join(rings)}))"

    if stype == 8:  # MultiPoint
        pts = reproject_points(shape.points, transformer)
        coords = ", ".join(f"{x:.8f} {y:.8f}" for x, y in pts)
        return f"MULTIPOINT({coords})"

    return None


# ---------------------------------------------------------------------------
# Derive PostGIS geometry type string from shapefile type code
# ---------------------------------------------------------------------------
def pg_geom_type(shapefile_type: int) -> str:
    base = shapefile_type % 10
    mapping = {1: "POINT", 3: "GEOMETRY", 5: "GEOMETRY", 8: "MULTIPOINT"}
    return mapping.get(base, "GEOMETRY")


# ---------------------------------------------------------------------------
# Derive a safe table name from the file stem
# ---------------------------------------------------------------------------
def table_name_from_path(path: str) -> str:
    stem = os.path.splitext(os.path.basename(path))[0]
    name = stem.lower()
    name = re.sub(r"[^a-z0-9]+", "_", name)
    name = name.strip("_")
    return name


# ---------------------------------------------------------------------------
# Main conversion
# ---------------------------------------------------------------------------
def convert(shp_path: str, table: str, schema: str, output: str, drop: bool):
    if not os.path.isfile(shp_path):
        sys.exit(f"ERROR: File not found: {shp_path}")

    prj_path = os.path.splitext(shp_path)[0] + ".prj"
    if not os.path.isfile(prj_path):
        sys.exit(f"ERROR: No .prj file found alongside {shp_path}")

    # Build transformer: source CRS from .prj → WGS84 decimal degrees
    with open(prj_path) as f:
        wkt = f.read()
    src_crs = CRS.from_wkt(wkt)
    dst_crs = CRS.from_epsg(4326)
    transformer = Transformer.from_crs(src_crs, dst_crs, always_xy=True)

    qualified = f"{schema}.{table}"

    with shapefile.Reader(shp_path) as sf:
        fields = sf.fields[1:]          # skip DeletionFlag
        records = sf.shapeRecords()
        geom_pg_type = pg_geom_type(sf.shapeType)

        # Build column list
        columns = []
        for fname, ftype, flen, fdec in fields:
            pg_type = dbf_field_to_pg_type(ftype, flen, fdec)
            col_name = re.sub(r"[^a-z0-9_]", "_", fname.lower()).strip("_")
            columns.append((col_name, pg_type))

        lines = []

        # Header
        lines.append("-- Generated by shp_to_sql.py")
        lines.append(f"-- Source : {os.path.abspath(shp_path)}")
        lines.append(f"-- Source CRS: {src_crs.name}")
        lines.append(f"-- Target CRS: WGS84 (EPSG:4326) — decimal degrees")
        lines.append("")

        if drop:
            lines.append(f"DROP TABLE IF EXISTS {qualified};")

        # CREATE TABLE
        col_defs = ",\n".join(
            f"    {col_name} {pg_type}" for col_name, pg_type in columns
        )
        lines.append(f"CREATE TABLE IF NOT EXISTS {qualified} (")
        lines.append(f"    id SERIAL PRIMARY KEY,")
        lines.append(col_defs + ",")
        lines.append(f"    geom GEOMETRY({geom_pg_type}, 4326)")
        lines.append(");")
        lines.append("")
        lines.append(f"SELECT AddGeometryColumn('{schema}', '{table}', 'geom', 4326, '{geom_pg_type}', 2);")
        lines.append("")

        # INSERT statements
        col_names = ", ".join(c[0] for c in columns)
        skipped = 0

        for rec in records:
            wkt_geom = shape_to_wkt(rec.shape, transformer)
            if wkt_geom is None:
                skipped += 1
                continue

            values = ", ".join(sql_literal(v) for v in rec.record)
            geom_expr = f"ST_GeomFromText('{wkt_geom}', 4326)"

            lines.append(
                f"INSERT INTO {qualified} ({col_names}, geom) VALUES ({values}, {geom_expr});"
            )

        lines.append("")
        lines.append(f"-- Total records: {len(records)}")
        if skipped:
            lines.append(f"-- Skipped (unsupported geometry): {skipped}")

    # Write output
    with open(output, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"Done. Written {len(records) - skipped} INSERT statements to: {output}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(
        description="Convert a Shapefile to PostGIS INSERT SQL (reprojected to WGS84).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("shapefile", help="Path to the .shp file")
    parser.add_argument("--table",  default=None, help="Override table name")
    parser.add_argument("--schema", default="public", help="Target schema (default: public)")
    parser.add_argument("--output", default=None, help="Output .sql file path")
    parser.add_argument("--drop",   action="store_true",
                        help="Prepend DROP TABLE IF EXISTS")

    args = parser.parse_args()

    table = args.table or table_name_from_path(args.shapefile)
    output = args.output or (
        os.path.join(
            os.path.dirname(os.path.abspath(args.shapefile)),
            table + ".sql",
        )
    )

    print(f"Shapefile : {args.shapefile}")
    print(f"Table     : {args.schema}.{table}")
    print(f"Output    : {output}")

    convert(args.shapefile, table, args.schema, output, args.drop)


if __name__ == "__main__":
    main()
