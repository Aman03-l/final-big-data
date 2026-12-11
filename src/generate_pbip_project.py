"""Generator proyek Power BI PBIP + TMDL + PBIR Enhanced 3 halaman / 26 visual.

Fitur:
- Idempoten: menimpa bersih folder definition tanpa menyentuh .pbi/cache.abf.
- Opsi --report-only agar bisa regenerasi 26 visual tanpa mengubah SemanticModel.
- Semua properti formatting dibungkus {"expr":{"Literal":{"Value":"..."}}}.
- Base theme bawaan CY24SU06 (tanpa theme custom agar tidak memicu Failed to load).
"""

from __future__ import annotations

import argparse
import json
import shutil
import uuid
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
DASHBOARD_DIR = BASE_DIR / "dashboard"
# Path Excel dihitung relatif terhadap root repo, jadi proyek tetap jalan
# walau folder repo dipindah/di-clone ke direktori lain.
DEFAULT_EXCEL_PATH = (BASE_DIR / "data_export" / "dataset_powerbi_ready.xlsx").as_posix()

NAMESPACE = uuid.UUID("7f3b5c10-91a4-4e2c-8b60-1234567890ab")


def stable_guid(key: str) -> str:
    return str(uuid.uuid5(NAMESPACE, key))


def lit_str(val: str) -> dict[str, Any]:
    escaped = val.replace("'", "''")
    return {"expr": {"Literal": {"Value": f"'{escaped}'"}}}


def lit_num(val: float | int) -> dict[str, Any]:
    return {"expr": {"Literal": {"Value": f"{val}D"}}}


def lit_bool(val: bool) -> dict[str, Any]:
    return {"expr": {"Literal": {"Value": "true" if val else "false"}}}


def color_solid(hex_color: str) -> dict[str, Any]:
    return {"solid": {"color": lit_str(hex_color)}}


def col_field(entity: str, prop: str, display_name: str | None = None) -> dict[str, Any]:
    obj: dict[str, Any] = {
        "field": {
            "Column": {
                "Expression": {"SourceRef": {"Entity": entity}},
                "Property": prop,
            }
        },
        "queryRef": f"{entity}.{prop}",
        "nativeQueryRef": display_name or prop,
    }
    if display_name:
        obj["displayName"] = display_name
    return obj


def measure_field(entity: str, prop: str, display_name: str | None = None) -> dict[str, Any]:
    obj: dict[str, Any] = {
        "field": {
            "Measure": {
                "Expression": {"SourceRef": {"Entity": entity}},
                "Property": prop,
            }
        },
        "queryRef": f"{entity}.{prop}",
        "nativeQueryRef": display_name or prop,
    }
    if display_name:
        obj["displayName"] = display_name
    return obj


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def build_semantic_model(root: Path, excel_path: str) -> None:
    sm_dir = root / "Dashboard_RS_Surabaya.SemanticModel"
    def_dir = sm_dir / "definition"
    if def_dir.exists():
        shutil.rmtree(def_dir)
    def_dir.mkdir(parents=True, exist_ok=True)

    _write_json(
        sm_dir / "definition.pbism",
        {"version": "4.2", "settings": {"qnaEnabled": False}},
    )
    _write_json(
        sm_dir / ".platform",
        {
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
            "metadata": {
                "type": "SemanticModel",
                "displayName": "Dashboard_RS_Surabaya",
            },
            "config": {
                "version": "2.0",
                "logicalId": stable_guid("semantic-model-logical-id"),
            },
        },
    )

    _write_text(
        def_dir / "database.tmdl",
        "database\n\tcompatibilityLevel: 1606\n",
    )

    _write_text(
        def_dir / "model.tmdl",
        """model Model
\tculture: en-US
\tdefaultPowerBIDataSourceVersion: powerBI_V3
\tsourceQueryCulture: id-ID
\tdataAccessOptions
\t\tlegacyRedirects
\t\treturnErrorValuesAsNull

ref table Ringkasan_RS
ref table Detail_Ulasan_Pasien
ref cultureInfo en-US
""",
    )

    _write_text(
        def_dir / "cultures" / "en-US.tmdl",
        "cultureInfo en-US\n",
    )

    _write_text(
        def_dir / "relationships.tmdl",
        f"""relationship {stable_guid("rel-detail-to-ringkasan")}
\tfromColumn: Detail_Ulasan_Pasien.nama_rumah_sakit
\ttoColumn: Ringkasan_RS.nama_rumah_sakit
\tcrossFilteringBehavior: oneDirection
""",
    )

    # Tabel 1: Ringkasan_RS
    excel_norm = excel_path.replace("\\", "/")
    nama_singkat_pairs = [
        ("RSUD Dr. Soetomo", "RSUD Dr. Soetomo"),
        ("Siloam Hospitals Surabaya", "Siloam Hospitals"),
        ("RS Jiwa Menur", "RS Jiwa Menur"),
        ("RSIA Pura Raharja", "RSIA Pura Raharja"),
        ("RSIA Ferina", "RSIA Ferina"),
        ("RSUD Haji Provinsi Jawa Timur", "RSUD Haji Jatim"),
        ("RS Premier Surabaya", "RS Premier"),
        ("RS Gotong Royong", "RS Gotong Royong"),
        ("RS Onkologi Surabaya", "RS Onkologi"),
        ("RSGM Nala Husada", "RSGM Nala Husada"),
        ("RSIA Putri Surabaya", "RSIA Putri"),
        ("RS Universitas Airlangga (RSUA)", "RSUA"),
        ("RS Mitra Keluarga Kenjeran", "Mitra Keluarga Kenjeran"),
        ("RS Bedah Manyar Medical Centre", "RS Bedah Manyar"),
        ("RSIA Kendangsari MERR", "RSIA Kendangsari MERR"),
        ("RS Husada Utama", "RS Husada Utama"),
        ("RSGM Universitas Airlangga", "RSGM Unair"),
        ("RS Royal Surabaya", "RS Royal"),
        ("RSIA Kendangsari", "RSIA Kendangsari"),
        ("RS UBAYA", "RS UBAYA"),
        ("RSUD Eka Candrarini", "RSUD Eka Candrarini"),
    ]
    m_lookup_items = ",\n\t\t\t\t\t\t".join(
        f'{{"{full}", "{short}"}}' for full, short in nama_singkat_pairs
    )

    ringkasan_cols = [
        ("nama_rumah_sakit", "string", True),
        ("tipe_rs", "string", False),
        ("kelas_rs", "string", False),
        ("kecamatan", "string", False),
        ("total_ulasan", "int64", False),
        ("rata_rata_bintang", "double", False),
        ("rata_skor_sentimen", "double", False),
        ("ulasan_positif", "int64", False),
        ("ulasan_netral", "int64", False),
        ("ulasan_negatif", "int64", False),
        ("persentase_positif", "double", False),
        ("persentase_negatif", "double", False),
        ("nama_singkat", "string", False),
    ]
    ringkasan_col_blocks = []
    for cname, dtype, is_key in ringkasan_cols:
        key_line = "\n\t\tisKey" if is_key else ""
        ringkasan_col_blocks.append(
            f"""\tcolumn {cname}
\t\tdataType: {dtype}{key_line}
\t\tlineageTag: {stable_guid(f"Ringkasan_RS.{cname}")}
\t\tsummarizeBy: none
\t\tsourceColumn: {cname}
"""
        )

    ringkasan_tmdl = (
        f"table Ringkasan_RS\n\tlineageTag: {stable_guid('table.Ringkasan_RS')}\n\n"
        + "\n".join(ringkasan_col_blocks)
        + f"""
\tpartition Ringkasan_RS = m
\t\tmode: import
\t\tsource =
\t\t\tlet
\t\t\t\tSource = Excel.Workbook(File.Contents("{excel_norm}"), null, true),
\t\t\t\tSheet = Source{{[Item="Ringkasan_RS",Kind="Sheet"]}}[Data],
\t\t\t\tPromoted = Table.PromoteHeaders(Sheet, [PromoteAllScalars=true]),
\t\t\t\tTyped = Table.TransformColumnTypes(Promoted, {{
\t\t\t\t\t{{"nama_rumah_sakit", type text}},
\t\t\t\t\t{{"tipe_rs", type text}},
\t\t\t\t\t{{"kelas_rs", type text}},
\t\t\t\t\t{{"kecamatan", type text}},
\t\t\t\t\t{{"total_ulasan", Int64.Type}},
\t\t\t\t\t{{"rata_rata_bintang", type number}},
\t\t\t\t\t{{"rata_skor_sentimen", type number}},
\t\t\t\t\t{{"ulasan_positif", Int64.Type}},
\t\t\t\t\t{{"ulasan_netral", Int64.Type}},
\t\t\t\t\t{{"ulasan_negatif", Int64.Type}},
\t\t\t\t\t{{"persentase_positif", type number}},
\t\t\t\t\t{{"persentase_negatif", type number}}
\t\t\t\t}}),
\t\t\t\tLookupList = {{
\t\t\t\t\t\t{m_lookup_items}
\t\t\t\t}},
\t\t\t\tWithShortName = Table.AddColumn(Typed, "nama_singkat", each
\t\t\t\t\tlet
\t\t\t\t\t\tMatched = List.Select(LookupList, (pair) => pair{{0}} = [nama_rumah_sakit])
\t\t\t\t\tin
\t\t\t\t\t\tif List.Count(Matched) > 0 then Matched{{0}}{{1}} else [nama_rumah_sakit],
\t\t\t\t\ttype text
\t\t\t\t)
\t\t\tin
\t\t\t\tWithShortName

\tannotation PBI_ResultType = Table
"""
    )
    _write_text(def_dir / "tables" / "Ringkasan_RS.tmdl", ringkasan_tmdl)

    # Tabel 2: Detail_Ulasan_Pasien + 10 Measure DAX berprefiks tabel
    detail_cols = [
        ("fact_id", "int64"),
        ("nama_rumah_sakit", "string"),
        ("tipe_rs", "string"),
        ("kelas_rs", "string"),
        ("kecamatan", "string"),
        ("rating_bintang", "int64"),
        ("tanggal_ulasan", "dateTime"),
        ("pengulas", "string"),
        ("ulasan_asli", "string"),
        ("label_sentimen", "string"),
        ("skor_sentimen", "double"),
        ("kategori_aspek", "string"),
        ("ringkasan_ai", "string"),
        ("dianalisis_pada", "dateTime"),
        ("aspek_label", "string"),
        ("sentimen_label", "string"),
    ]
    detail_col_blocks = []
    for cname, dtype in detail_cols:
        fmt_line = "\n\t\tformatString: Short Date" if cname == "tanggal_ulasan" else ""
        ann_line = (
            "\n\n\t\tannotation SummarizationSetBy = User"
            if dtype in ("int64", "double")
            else ""
        )
        detail_col_blocks.append(
            f"""\tcolumn {cname}
\t\tdataType: {dtype}{fmt_line}
\t\tlineageTag: {stable_guid(f"Detail_Ulasan_Pasien.{cname}")}
\t\tsummarizeBy: none
\t\tsourceColumn: {cname}{ann_line}
"""
        )

    measures = [
        ("Total Ulasan", "COUNTROWS('Detail_Ulasan_Pasien')", "#,0"),
        (
            "Ulasan Positif",
            "CALCULATE([Total Ulasan], 'Detail_Ulasan_Pasien'[label_sentimen] = \"positif\")",
            "#,0",
        ),
        (
            "Ulasan Negatif",
            "CALCULATE([Total Ulasan], 'Detail_Ulasan_Pasien'[label_sentimen] = \"negatif\")",
            "#,0",
        ),
        (
            "Ulasan Netral",
            "CALCULATE([Total Ulasan], 'Detail_Ulasan_Pasien'[label_sentimen] = \"netral\")",
            "#,0",
        ),
        (
            "% Ulasan Positif",
            "DIVIDE([Ulasan Positif], [Total Ulasan])",
            "0.0%",
        ),
        (
            "% Ulasan Negatif",
            "DIVIDE([Ulasan Negatif], [Total Ulasan])",
            "0.0%",
        ),
        (
            "Net Sentiment Score",
            "DIVIDE([Ulasan Positif] - [Ulasan Negatif], [Total Ulasan])",
            "+0.000;-0.000;0.000",
        ),
        (
            "Rata Skor Sentimen AI",
            "AVERAGE('Detail_Ulasan_Pasien'[skor_sentimen])",
            "+0.000;-0.000;0.000",
        ),
        (
            "Rata Bintang",
            "AVERAGE('Detail_Ulasan_Pasien'[rating_bintang])",
            "0.00",
        ),
        (
            "Jumlah Rumah Sakit",
            "DISTINCTCOUNT('Detail_Ulasan_Pasien'[nama_rumah_sakit])",
            "#,0",
        ),
    ]
    measure_blocks = []
    for mname, expr, fmt in measures:
        measure_blocks.append(
            f"""\tmeasure '{mname}' = {expr}
\t\tformatString: {fmt}
\t\tlineageTag: {stable_guid(f"measure.{mname}")}
"""
        )

    detail_tmdl = (
        f"table Detail_Ulasan_Pasien\n\tlineageTag: {stable_guid('table.Detail_Ulasan_Pasien')}\n\n"
        + "\n".join(measure_blocks)
        + "\n"
        + "\n".join(detail_col_blocks)
        + f"""
\tpartition Detail_Ulasan_Pasien = m
\t\tmode: import
\t\tsource =
\t\t\tlet
\t\t\t\tSource = Excel.Workbook(File.Contents("{excel_norm}"), null, true),
\t\t\t\tSheet = Source{{[Item="Detail_Ulasan_Pasien",Kind="Sheet"]}}[Data],
\t\t\t\tPromoted = Table.PromoteHeaders(Sheet, [PromoteAllScalars=true]),
\t\t\t\tTyped = Table.TransformColumnTypes(Promoted, {{
\t\t\t\t\t{{"fact_id", Int64.Type}},
\t\t\t\t\t{{"nama_rumah_sakit", type text}},
\t\t\t\t\t{{"tipe_rs", type text}},
\t\t\t\t\t{{"kelas_rs", type text}},
\t\t\t\t\t{{"kecamatan", type text}},
\t\t\t\t\t{{"rating_bintang", Int64.Type}},
\t\t\t\t\t{{"tanggal_ulasan", type date}},
\t\t\t\t\t{{"pengulas", type text}},
\t\t\t\t\t{{"ulasan_asli", type text}},
\t\t\t\t\t{{"label_sentimen", type text}},
\t\t\t\t\t{{"skor_sentimen", type number}},
\t\t\t\t\t{{"kategori_aspek", type text}},
\t\t\t\t\t{{"ringkasan_ai", type text}},
\t\t\t\t\t{{"dianalisis_pada", type datetime}}
\t\t\t\t}}),
\t\t\t\tWithAspek = Table.AddColumn(Typed, "aspek_label", each
\t\t\t\t\tif [kategori_aspek] = "pelayanan_nakes" then "Pelayanan Nakes"
\t\t\t\t\telse if [kategori_aspek] = "kebersihan_fasilitas" then "Kebersihan & Fasilitas"
\t\t\t\t\telse if [kategori_aspek] = "biaya_administrasi" then "Biaya & Administrasi"
\t\t\t\t\telse if [kategori_aspek] = "antrean_bpjs" then "Antrean & BPJS"
\t\t\t\t\telse if [kategori_aspek] = "farmasi_obat" then "Farmasi & Obat"
\t\t\t\t\telse "Lainnya",
\t\t\t\t\ttype text
\t\t\t\t),
\t\t\t\tWithSentimen = Table.AddColumn(WithAspek, "sentimen_label", each
\t\t\t\t\tif [label_sentimen] = "positif" then "Positif"
\t\t\t\t\telse if [label_sentimen] = "negatif" then "Negatif"
\t\t\t\t\telse "Netral",
\t\t\t\t\ttype text
\t\t\t\t)
\t\t\tin
\t\t\t\tWithSentimen

\tannotation PBI_ResultType = Table
"""
    )
    _write_text(def_dir / "tables" / "Detail_Ulasan_Pasien.tmdl", detail_tmdl)


def _base_visual(
    name: str,
    vtype: str,
    pos: tuple[int, int, int, int],
    tab_order: int,
    query: dict[str, Any] | None = None,
    objects: dict[str, Any] | None = None,
    vc_objects: dict[str, Any] | None = None,
) -> dict[str, Any]:
    x, y, w, h = pos
    visual_body: dict[str, Any] = {
        "visualType": vtype,
        "drillFilterOtherVisuals": True,
    }
    if query is not None:
        visual_body["query"] = query
    if objects is not None:
        visual_body["objects"] = objects
    if vc_objects is not None:
        visual_body["visualContainerObjects"] = vc_objects
    return {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/1.5.0/schema.json",
        "name": name,
        "position": {
            "x": x,
            "y": y,
            "z": tab_order * 100,
            "width": w,
            "height": h,
            "tabOrder": tab_order * 100,
        },
        "visual": visual_body,
    }


def make_textbox(
    name: str,
    text: str,
    pos: tuple[int, int, int, int],
    tab_order: int,
    font_size: int = 16,
    color: str = "#0F1B2D",
    bg: str | None = None,
) -> dict[str, Any]:
    vc_objs: dict[str, Any] = {
        "visualHeader": [{"properties": {"show": lit_bool(False)}}],
        "title": [{"properties": {"show": lit_bool(False)}}],
    }
    if bg:
        vc_objs["background"] = [{"properties": {"show": lit_bool(True), "color": color_solid(bg)}}]
    else:
        vc_objs["background"] = [{"properties": {"show": lit_bool(False)}}]

    objects = {
        "general": [
            {
                "properties": {
                    "paragraphs": [
                        {
                            "textRuns": [
                                {
                                    "value": text,
                                    "textStyle": {
                                        "fontFamily": "Segoe UI",
                                        "fontSize": f"{font_size}pt",
                                        "fontWeight": "bold",
                                        "color": color,
                                    },
                                }
                            ]
                        }
                    ]
                }
            }
        ]
    }
    return _base_visual(name, "textbox", pos, tab_order, objects=objects, vc_objects=vc_objs)


def make_card(
    name: str,
    measure_name: str,
    display_label: str,
    pos: tuple[int, int, int, int],
    tab_order: int,
    accent: str = "#0F1B2D",
) -> dict[str, Any]:
    query = {
        "queryState": {
            "Values": {
                "projections": [measure_field("Detail_Ulasan_Pasien", measure_name, display_label)]
            }
        }
    }
    objects = {
        "labels": [
            {
                "properties": {
                    "color": color_solid(accent),
                    "fontSize": lit_num(26),
                    "bold": lit_bool(True),
                }
            }
        ],
        "categoryLabels": [
            {
                "properties": {
                    "show": lit_bool(True),
                    "color": color_solid("#475569"),
                    "fontSize": lit_num(11),
                }
            }
        ],
    }
    vc_objs = {
        "background": [{"properties": {"show": lit_bool(True), "color": color_solid("#FFFFFF")}}],
        "border": [
            {
                "properties": {
                    "show": lit_bool(True),
                    "color": color_solid("#E2E8F0"),
                    "radius": lit_num(8),
                }
            }
        ],
        "visualHeader": [{"properties": {"show": lit_bool(False)}}],
        "title": [{"properties": {"show": lit_bool(False)}}],
    }
    return _base_visual(name, "card", pos, tab_order, query=query, objects=objects, vc_objects=vc_objs)


def make_slicer(
    name: str,
    entity: str,
    col: str,
    display_label: str,
    pos: tuple[int, int, int, int],
    tab_order: int,
) -> dict[str, Any]:
    query = {
        "queryState": {
            "Values": {"projections": [col_field(entity, col, display_label)]}
        }
    }
    objects = {
        "data": [{"properties": {"mode": lit_str("Dropdown")}}],
        "header": [{"properties": {"show": lit_bool(False)}}],
        "items": [{"properties": {"fontColor": color_solid("#0F1B2D")}}],
    }
    vc_objs = {
        "background": [{"properties": {"show": lit_bool(True), "color": color_solid("#FFFFFF")}}],
        "border": [
            {
                "properties": {
                    "show": lit_bool(True),
                    "color": color_solid("#CBD5E1"),
                    "radius": lit_num(6),
                }
            }
        ],
        "visualHeader": [{"properties": {"show": lit_bool(False)}}],
        "title": [
            {
                "properties": {
                    "show": lit_bool(True),
                    "text": lit_str(display_label),
                    "fontSize": lit_num(10),
                    "fontColor": color_solid("#475569"),
                }
            }
        ],
    }
    return _base_visual(name, "slicer", pos, tab_order, query=query, objects=objects, vc_objects=vc_objs)


def make_bar_chart(
    name: str,
    cat_entity: str,
    cat_col: str,
    cat_label: str,
    measure_name: str,
    measure_label: str,
    pos: tuple[int, int, int, int],
    tab_order: int,
    bar_color: str = "#0E9F8E",
    tooltip_measure: str | None = None,
) -> dict[str, Any]:
    qstate: dict[str, Any] = {
        "Category": {"projections": [col_field(cat_entity, cat_col, cat_label)]},
        "Y": {"projections": [measure_field("Detail_Ulasan_Pasien", measure_name, measure_label)]},
    }
    if tooltip_measure:
        qstate["Tooltips"] = {
            "projections": [
                measure_field("Detail_Ulasan_Pasien", tooltip_measure, tooltip_measure)
            ]
        }

    query = {
        "queryState": qstate,
        "sortDefinition": {
            "sort": [
                {
                    "field": {
                        "Measure": {
                            "Expression": {"SourceRef": {"Entity": "Detail_Ulasan_Pasien"}},
                            "Property": measure_name,
                        }
                    },
                    "direction": "Descending",
                }
            ]
        },
    }
    objects = {
        "dataPoint": [{"properties": {"fill": color_solid(bar_color)}}],
        "labels": [
            {
                "properties": {
                    "show": lit_bool(True),
                    "fontSize": lit_num(9),
                    "color": color_solid("#0F1B2D"),
                }
            }
        ],
        "categoryAxis": [{"properties": {"fontSize": lit_num(9), "showAxisTitle": lit_bool(False)}}],
        "valueAxis": [{"properties": {"fontSize": lit_num(9), "showAxisTitle": lit_bool(False)}}],
    }
    vc_objs = {
        "background": [{"properties": {"show": lit_bool(True), "color": color_solid("#FFFFFF")}}],
        "border": [
            {
                "properties": {
                    "show": lit_bool(True),
                    "color": color_solid("#E2E8F0"),
                    "radius": lit_num(8),
                }
            }
        ],
        "visualHeader": [{"properties": {"show": lit_bool(False)}}],
        "title": [{"properties": {"show": lit_bool(False)}}],
    }
    return _base_visual(name, "barChart", pos, tab_order, query=query, objects=objects, vc_objects=vc_objs)


def make_donut_chart(
    name: str,
    pos: tuple[int, int, int, int],
    tab_order: int,
) -> dict[str, Any]:
    query = {
        "queryState": {
            "Category": {
                "projections": [col_field("Detail_Ulasan_Pasien", "sentimen_label", "Sentimen")]
            },
            "Y": {
                "projections": [measure_field("Detail_Ulasan_Pasien", "Total Ulasan", "Total Ulasan")]
            },
        }
    }
    objects = {
        "legend": [
            {
                "properties": {
                    "show": lit_bool(True),
                    "position": lit_str("Bottom"),
                    "fontSize": lit_num(10),
                }
            }
        ],
        "labels": [
            {
                "properties": {
                    "show": lit_bool(True),
                    "labelStyle": lit_str("Data value, percent of total"),
                    "fontSize": lit_num(10),
                }
            }
        ],
    }
    vc_objs = {
        "background": [{"properties": {"show": lit_bool(True), "color": color_solid("#FFFFFF")}}],
        "border": [
            {
                "properties": {
                    "show": lit_bool(True),
                    "color": color_solid("#E2E8F0"),
                    "radius": lit_num(8),
                }
            }
        ],
        "visualHeader": [{"properties": {"show": lit_bool(False)}}],
        "title": [{"properties": {"show": lit_bool(False)}}],
    }
    return _base_visual(name, "donutChart", pos, tab_order, query=query, objects=objects, vc_objects=vc_objs)


def make_table(
    name: str,
    projections: list[dict[str, Any]],
    pos: tuple[int, int, int, int],
    tab_order: int,
    sort_field: dict[str, Any] | None = None,
    sort_direction: str = "Descending",
) -> dict[str, Any]:
    query: dict[str, Any] = {"queryState": {"Values": {"projections": projections}}}
    if sort_field is not None:
        query["sortDefinition"] = {
            "sort": [{"field": sort_field, "direction": sort_direction}]
        }
    objects = {
        "columnHeaders": [
            {
                "properties": {
                    "fontColor": color_solid("#FFFFFF"),
                    "backColor": color_solid("#0F1B2D"),
                    "fontSize": lit_num(10),
                    "bold": lit_bool(True),
                }
            }
        ],
        "values": [
            {
                "properties": {
                    "fontColorPrimary": color_solid("#0F1B2D"),
                    "fontSize": lit_num(9),
                }
            }
        ],
    }
    vc_objs = {
        "background": [{"properties": {"show": lit_bool(True), "color": color_solid("#FFFFFF")}}],
        "border": [
            {
                "properties": {
                    "show": lit_bool(True),
                    "color": color_solid("#E2E8F0"),
                    "radius": lit_num(8),
                }
            }
        ],
        "visualHeader": [{"properties": {"show": lit_bool(False)}}],
        "title": [{"properties": {"show": lit_bool(False)}}],
    }
    return _base_visual(name, "tableEx", pos, tab_order, query=query, objects=objects, vc_objects=vc_objs)


def build_report(root: Path) -> int:
    rep_dir = root / "Dashboard_RS_Surabaya.Report"
    def_dir = rep_dir / "definition"
    if def_dir.exists():
        shutil.rmtree(def_dir)
    def_dir.mkdir(parents=True, exist_ok=True)

    _write_json(
        rep_dir / "definition.pbir",
        {
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definitionProperties/2.0.0/schema.json",
            "version": "4.0",
            "datasetReference": {
                "byPath": {"path": "../Dashboard_RS_Surabaya.SemanticModel"}
            },
        },
    )
    _write_json(
        rep_dir / ".platform",
        {
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
            "metadata": {
                "type": "Report",
                "displayName": "Dashboard_RS_Surabaya",
            },
            "config": {
                "version": "2.0",
                "logicalId": stable_guid("report-logical-id"),
            },
        },
    )
    _write_json(
        def_dir / "version.json",
        {
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/versionMetadata/1.0.0/schema.json",
            "version": "2.0.0",
        },
    )
    _write_json(
        def_dir / "report.json",
        {
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/report/1.2.0/schema.json",
            "themeCollection": {
                "baseTheme": {
                    "name": "CY24SU06",
                    "reportVersionAtImport": "5.56",
                    "type": "SharedResources",
                }
            },
            "settings": {
                "useStylableVisualContainerHeader": True,
                "defaultDrillFilterOtherVisuals": True,
            },
        },
    )

    pages_spec = [
        (
            "page1_ringkasan_eksekutif",
            "Ringkasan Eksekutif",
            [
                # Textbox 1: Judul halaman 1
                make_textbox(
                    "p1_title",
                    "Analitik Sentimen Ulasan 21 Rumah Sakit Surabaya Timur — Ringkasan Eksekutif",
                    (20, 12, 1240, 38),
                    1,
                    font_size=16,
                    color="#0F1B2D",
                ),
                # 4 KPI Cards
                make_card("p1_kpi_total", "Total Ulasan", "Total Ulasan", (20, 58, 295, 88), 2, "#0F1B2D"),
                make_card("p1_kpi_pos", "% Ulasan Positif", "% Ulasan Positif", (335, 58, 295, 88), 3, "#16A34A"),
                make_card("p1_kpi_neg", "% Ulasan Negatif", "% Ulasan Negatif", (650, 58, 295, 88), 4, "#DC2626"),
                make_card("p1_kpi_nss", "Net Sentiment Score", "Net Sentiment Score", (965, 58, 295, 88), 5, "#0E9F8E"),
                # 3 Slicers (aspek_label, tipe_rs, kecamatan)
                make_slicer("p1_slicer_aspek", "Detail_Ulasan_Pasien", "aspek_label", "Aspek", (20, 156, 400, 62), 6),
                make_slicer("p1_slicer_tipe", "Ringkasan_RS", "tipe_rs", "Jenis RS", (440, 156, 400, 62), 7),
                make_slicer("p1_slicer_kec", "Ringkasan_RS", "kecamatan", "Kecamatan", (860, 156, 400, 62), 8),
                # Textbox 2: Judul bar NSS
                make_textbox(
                    "p1_title_bar_nss",
                    "Net Sentiment Score per Rumah Sakit (Urut Menurun)",
                    (20, 228, 760, 28),
                    9,
                    font_size=12,
                    color="#0F1B2D",
                ),
                # Bar chart horizontal NSS per RS (height = 448 >= 400 px)
                make_bar_chart(
                    "p1_bar_nss_rs",
                    "Ringkasan_RS",
                    "nama_singkat",
                    "Rumah Sakit",
                    "Net Sentiment Score",
                    "Net Sentiment Score",
                    (20, 258, 760, 448),
                    10,
                    bar_color="#0E9F8E",
                    tooltip_measure="Total Ulasan",
                ),
                # Textbox 3: Judul donut
                make_textbox(
                    "p1_title_donut",
                    "Distribusi Sentimen Ulasan Pasien",
                    (800, 228, 460, 28),
                    11,
                    font_size=12,
                    color="#0F1B2D",
                ),
                # Donut chart distribusi sentimen
                make_donut_chart("p1_donut_sentimen", (800, 258, 460, 448), 12),
            ],
        ),
        (
            "page2_akar_masalah",
            "Analisis Akar Masalah",
            [
                # Textbox 4: Judul halaman 2
                make_textbox(
                    "p2_title",
                    "Analisis Akar Masalah — Distribusi & Skor Sentimen per Aspek Layanan",
                    (20, 12, 1240, 38),
                    1,
                    font_size=16,
                    color="#0F1B2D",
                ),
                # 2 KPI Cards
                make_card("p2_kpi_neg", "Ulasan Negatif", "Ulasan Negatif", (20, 58, 610, 88), 2, "#DC2626"),
                make_card("p2_kpi_avg", "Rata Skor Sentimen AI", "Rata Skor Sentimen AI", (650, 58, 610, 88), 3, "#0E9F8E"),
                # Textbox 5: Judul bar jumlah per aspek
                make_textbox(
                    "p2_title_bar_count",
                    "Jumlah Ulasan per Kategori Aspek",
                    (20, 158, 610, 28),
                    4,
                    font_size=12,
                    color="#0F1B2D",
                ),
                # Bar chart jumlah ulasan per aspek
                make_bar_chart(
                    "p2_bar_count_aspek",
                    "Detail_Ulasan_Pasien",
                    "aspek_label",
                    "Kategori Aspek",
                    "Total Ulasan",
                    "Total Ulasan",
                    (20, 188, 610, 250),
                    5,
                    bar_color="#0F1B2D",
                ),
                # Textbox 6: Judul bar rata skor per aspek
                make_textbox(
                    "p2_title_bar_score",
                    "Rata-Rata Skor Sentimen AI per Kategori Aspek",
                    (650, 158, 610, 28),
                    6,
                    font_size=12,
                    color="#0F1B2D",
                ),
                # Bar chart rata skor AI per aspek
                make_bar_chart(
                    "p2_bar_score_aspek",
                    "Detail_Ulasan_Pasien",
                    "aspek_label",
                    "Kategori Aspek",
                    "Rata Skor Sentimen AI",
                    "Rata Skor Sentimen AI",
                    (650, 188, 610, 250),
                    7,
                    bar_color="#0E9F8E",
                ),
                # Tabel ringkas per aspek (urut skor terburuk dulu)
                make_table(
                    "p2_table_aspek",
                    [
                        col_field("Detail_Ulasan_Pasien", "aspek_label", "Kategori Aspek"),
                        measure_field("Detail_Ulasan_Pasien", "Total Ulasan", "Jumlah Ulasan"),
                        measure_field("Detail_Ulasan_Pasien", "Rata Skor Sentimen AI", "Rata Skor AI"),
                    ],
                    (20, 452, 1240, 252),
                    8,
                    sort_field={
                        "Measure": {
                            "Expression": {"SourceRef": {"Entity": "Detail_Ulasan_Pasien"}},
                            "Property": "Rata Skor Sentimen AI",
                        }
                    },
                    sort_direction="Ascending",
                ),
            ],
        ),
        (
            "page3_detail_ulasan",
            "Detail Ulasan & Ringkasan AI",
            [
                # Textbox 7: Judul halaman 3
                make_textbox(
                    "p3_title",
                    "Detail Ulasan Pasien & Ringkasan AI",
                    (20, 12, 1240, 38),
                    1,
                    font_size=16,
                    color="#0F1B2D",
                ),
                # 2 KPI kecil
                make_card("p3_kpi_total", "Total Ulasan", "Total Ulasan", (20, 58, 290, 76), 2, "#0F1B2D"),
                make_card("p3_kpi_bintang", "Rata Bintang", "Rata Bintang", (330, 58, 290, 76), 3, "#0E9F8E"),
                # 2 Slicer (rumah sakit, sentimen)
                make_slicer("p3_slicer_rs", "Ringkasan_RS", "nama_rumah_sakit", "Rumah Sakit", (640, 58, 360, 76), 4),
                make_slicer("p3_slicer_sentimen", "Detail_Ulasan_Pasien", "sentimen_label", "Sentimen", (1020, 58, 240, 76), 5),
                # Tabel detail 8 kolom (urut tanggal ulasan terbaru dulu)
                make_table(
                    "p3_table_detail",
                    [
                        col_field("Detail_Ulasan_Pasien", "nama_rumah_sakit", "Rumah Sakit"),
                        col_field("Detail_Ulasan_Pasien", "pengulas", "Pengulas"),
                        col_field("Detail_Ulasan_Pasien", "rating_bintang", "Bintang"),
                        col_field("Detail_Ulasan_Pasien", "sentimen_label", "Sentimen"),
                        col_field("Detail_Ulasan_Pasien", "skor_sentimen", "Skor AI"),
                        col_field("Detail_Ulasan_Pasien", "aspek_label", "Aspek"),
                        col_field("Detail_Ulasan_Pasien", "ringkasan_ai", "Ringkasan AI"),
                        col_field("Detail_Ulasan_Pasien", "tanggal_ulasan", "Tanggal"),
                    ],
                    (20, 146, 1240, 558),
                    6,
                    sort_field={
                        "Column": {
                            "Expression": {"SourceRef": {"Entity": "Detail_Ulasan_Pasien"}},
                            "Property": "tanggal_ulasan",
                        }
                    },
                    sort_direction="Descending",
                ),
            ],
        ),
    ]

    page_order = [p[0] for p in pages_spec]
    _write_json(
        def_dir / "pages" / "pages.json",
        {
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/pagesMetadata/1.0.0/schema.json",
            "pageOrder": page_order,
            "activePageName": page_order[0],
        },
    )

    total_visuals = 0
    for page_id, display_name, visuals in pages_spec:
        page_dir = def_dir / "pages" / page_id
        _write_json(
            page_dir / "page.json",
            {
                "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/page/1.3.0/schema.json",
                "name": page_id,
                "displayName": display_name,
                "displayOption": "FitToPage",
                "height": 720,
                "width": 1280,
                "objects": {
                    "background": [
                        {
                            "properties": {
                                "color": color_solid("#F1F5F9"),
                                "transparency": lit_num(0),
                            }
                        }
                    ]
                },
            },
        )
        for vis in visuals:
            vname = vis["name"]
            _write_json(page_dir / "visuals" / vname / "visual.json", vis)
            total_visuals += 1

    return total_visuals


def build_pbip_entrypoint(root: Path) -> None:
    _write_json(
        root / "Dashboard_RS_Surabaya.pbip",
        {
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/pbip/pbipProperties/1.0.0/schema.json",
            "version": "1.0",
            "artifacts": [
                {"report": {"path": "Dashboard_RS_Surabaya.Report"}}
            ],
            "settings": {"enableAutoRecovery": True},
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generator PBIP (TMDL + PBIR Enhanced 3 halaman / 26 visual)."
    )
    parser.add_argument(
        "--excel-path",
        default=DEFAULT_EXCEL_PATH,
        help="Path absolut file Excel dataset_powerbi_ready.xlsx untuk M-query.",
    )
    parser.add_argument(
        "--report-only",
        action="store_true",
        help="Hanya tulis ulang folder Report/definition (tidak menyentuh SemanticModel).",
    )
    args = parser.parse_args()

    DASHBOARD_DIR.mkdir(parents=True, exist_ok=True)
    build_pbip_entrypoint(DASHBOARD_DIR)
    if not args.report_only:
        build_semantic_model(DASHBOARD_DIR, args.excel_path)
    total_visuals = build_report(DASHBOARD_DIR)
    print(
        f"PBIP selesai dibuat di {DASHBOARD_DIR}: 3 halaman, {total_visuals} visual "
        f"(report_only={args.report_only})."
    )
    print("Langkah berikutnya di Power BI Desktop: buka dashboard/Dashboard_RS_Surabaya.pbip -> Home -> Refresh -> Save.")


if __name__ == "__main__":
    main()
