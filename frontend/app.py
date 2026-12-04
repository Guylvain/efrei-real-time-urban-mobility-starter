"""Tableau de bord métier — supervision de la flotte Dott à Paris (Streamlit).

Toutes les données viennent de l'API FastAPI (variable API_URL). Rien n'est codé en dur.
Lancer en local : streamlit run frontend/app.py (depuis la racine du dépôt, pour le thème
de .streamlit/config.toml)
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from html import escape
from pathlib import Path

import pandas as pd
import plotly.express as px
import pydeck as pdk
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from frontend.api_client import (  # noqa: E402
    APIClient, APIError, Filters, grid_cells, with_colors,
)

st.set_page_config(page_title="Urban Mobility — Dott Paris", page_icon="🛴", layout="wide")

ACCENT = "#FFD60A"
LEVEL_HEX = {"critique": "#ef4444", "faible": "#f59e0b", "correct": "#22c55e"}
STATUS_HEX = {"Disponible": "#22c55e", "Réservé": "#60a5fa", "Désactivé": "#6b7280"}
PERIODS = {"6 heures": 6, "24 heures": 24, "3 jours": 72, "7 jours": 168}
MAP_MODES = ["Points", "Relief 3D"]
PLOTLY_CONFIG = {"displayModeBar": False}
TOOLTIP_STYLE = {"backgroundColor": "#17181D", "color": "#ECECEF", "fontSize": "12px",
                 "border": "1px solid #2A2B31", "borderRadius": "10px", "padding": "8px 10px"}

CSS = """
<style>
.block-container {padding-top: 1.4rem; padding-bottom: 2rem; max-width: 1560px;}
header[data-testid="stHeader"] {background: transparent;}
h1, h2, h3 {letter-spacing: -0.02em;}

/* Panneau latéral façon panneau flottant */
section[data-testid="stSidebar"] {border-right: 1px solid #1F2026;}
.um-brand {display: flex; align-items: center; gap: 10px; margin: 0 0 18px;}
.um-brand b {font-size: 1.05rem; letter-spacing: -0.01em;}
.um-dot {width: 12px; height: 12px; border-radius: 50%; background: #FFD60A; flex: none;
  box-shadow: 0 0 0 4px rgba(255, 214, 10, .16), 0 0 16px rgba(255, 214, 10, .55);}
.um-side-title {font-size: .72rem; font-weight: 600; text-transform: uppercase;
  letter-spacing: .08em; color: #8B8D97; margin: 18px 0 6px;}
button[kind="primary"] {color: #111216 !important; font-weight: 600 !important;}

/* En-tête */
.um-header {display: flex; align-items: center; gap: 14px; flex-wrap: wrap;}
.um-title {font-size: 1.6rem; font-weight: 700; letter-spacing: -0.025em; margin: 0;
  color: #ECECEF; line-height: 1.2;}
.um-title .um-sub {color: #8B8D97; font-weight: 500;}
.um-live {margin-left: auto; display: inline-flex; align-items: center; gap: 8px;
  padding: 6px 13px; border-radius: 999px; background: #17181D; border: 1px solid #2A2B31;
  font-size: .85rem; font-weight: 600; font-variant-numeric: tabular-nums;}
.um-live i {width: 8px; height: 8px; border-radius: 50%; background: #22c55e;
  box-shadow: 0 0 8px #22c55e; animation: um-pulse 2s ease-in-out infinite;}
@keyframes um-pulse {50% {opacity: .35;}}
.um-chips {display: flex; flex-wrap: wrap; gap: 8px; margin: 10px 0 16px;}
.um-chip {padding: 5px 12px; border-radius: 999px; background: #131418;
  border: 1px solid #24252B; color: #A9ABB4; font-size: .8rem;}
.um-chip b {color: #ECECEF; font-weight: 600;}

/* Tuiles d'indicateurs */
.um-kpis {display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 10px;
  margin-bottom: 14px;}
.um-kpi {background: linear-gradient(180deg, rgba(255,255,255,.045), rgba(255,255,255,.015));
  border: 1px solid #24252B; border-radius: 16px; padding: 14px 16px;}
.um-kpi .l {color: #8B8D97; font-size: .72rem; font-weight: 600; text-transform: uppercase;
  letter-spacing: .06em;}
.um-kpi .v {font-size: 1.7rem; font-weight: 700; letter-spacing: -0.03em; margin-top: 4px;
  font-variant-numeric: tabular-nums; line-height: 1.15;}
.um-kpi .v small {font-size: .95rem; color: #8B8D97; font-weight: 500; margin-left: 2px;}
.um-kpi.accent .v {color: #FFD60A;}
.um-kpi.alert {border-color: rgba(239, 68, 68, .45);
  background: linear-gradient(180deg, rgba(239,68,68,.14), rgba(239,68,68,.03));}
.um-kpi.alert .v {color: #f87171;}
@media (max-width: 1200px) {.um-kpis {grid-template-columns: repeat(4, minmax(0, 1fr));}}

/* Cartes « verre » : conteneurs créés avec key="card-…" */
div[class*="st-key-card-"] {background: linear-gradient(180deg, rgba(255,255,255,.035),
  rgba(255,255,255,.012)); border: 1px solid #24252B; border-radius: 18px; padding: 16px 18px;}
.um-section {font-size: .74rem; font-weight: 600; text-transform: uppercase;
  letter-spacing: .08em; color: #8B8D97; margin: 0 0 10px;}
.um-legend {display: flex; gap: 14px; flex-wrap: wrap; color: #A9ABB4; font-size: .8rem;
  margin-top: 10px;}
.um-legend i {display: inline-block; width: 9px; height: 9px; border-radius: 50%;
  margin-right: 6px; vertical-align: 0;}
[data-testid="stDeckGlJsonChart"] {border-radius: 14px; overflow: hidden;}
div.st-key-card-fiche {min-height: 652px;}

/* Fiche du véhicule */
.um-detail-id {font-size: 1.15rem; font-weight: 700; letter-spacing: -0.01em;
  word-break: break-all;}
.um-badge {display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: .75rem;
  font-weight: 600; margin: 6px 0 12px;}
.um-rows {display: grid; grid-template-columns: auto 1fr; gap: 7px 14px; font-size: .86rem;}
.um-rows dt {color: #8B8D97;}
.um-rows dd {margin: 0; text-align: right; font-variant-numeric: tabular-nums;}
.um-empty {color: #8B8D97; font-size: .86rem; line-height: 1.5;}
</style>
"""


@st.cache_resource
def client() -> APIClient:
    return APIClient()


@st.cache_data(ttl=20, show_spinner=False)
def fetch(method: str, *args):
    return getattr(client(), method)(*args)


def paris_time(value: str) -> pd.Timestamp:
    return pd.Timestamp(value).tz_convert("Europe/Paris")


def fmt_time(value: str | None) -> str:
    if not value:
        return "aucune collecte"
    moment = paris_time(value)
    age = datetime.now(timezone.utc) - moment.to_pydatetime()
    minutes = int(age.total_seconds() // 60)
    return f"{moment:%d/%m/%Y %H:%M:%S} (il y a {minutes} min)"


def fmt_int(value: int) -> str:
    return f"{value:,}".replace(",", " ")


def chip(label: str, value: str) -> str:
    return f"<span class='um-chip'>{label} <b>{escape(value)}</b></span>"


def info_chips(kpis: dict) -> str:
    chips = [chip("Dernière ingestion", fmt_time(kpis.get("last_ingestion")))]
    weather = kpis.get("weather")
    if not weather:
        chips.append(chip("Météo", "pas encore relevée"))
    else:
        def show(key: str, unit: str) -> str:
            value = weather.get(key)
            return "—" if value is None else f"{value:g} {unit}"
        chips += [chip("Paris", show("temperature", "°C")),
                  chip("Humidité", show("humidity", "%")),
                  chip("Pluie", show("precipitation", "mm")),
                  chip("Vent", show("wind_speed", "km/h")),
                  chip("Relevé", f"{paris_time(weather['observed_at']):%H:%M}")]
    return f"<div class='um-chips'>{''.join(chips)}</div>"


def header(kpis: dict | None) -> None:
    now = pd.Timestamp.now(tz="Europe/Paris")
    st.markdown(
        "<div class='um-header'>"
        "<div class='um-title'>Urban Mobility "
        "<span class='um-sub'>· flotte Dott à Paris</span></div>"
        f"<span class='um-live'><i></i>En direct · {now:%H:%M}</span></div>"
        + (info_chips(kpis) if kpis else ""),
        unsafe_allow_html=True,
    )


def sidebar() -> tuple[Filters, int, bool]:
    st.sidebar.markdown(
        "<div class='um-brand'><span class='um-dot'></span><b>Urban Mobility</b></div>",
        unsafe_allow_html=True)
    if "critical_only" not in st.session_state:
        st.session_state.critical_only = False

    label = ("Voir toute la flotte" if st.session_state.critical_only
             else "Véhicules critiques (< 20 %)")
    if st.sidebar.button(label, use_container_width=True, type="primary",
                         icon=":material/battery_alert:"):
        st.session_state.critical_only = not st.session_state.critical_only
        st.rerun()

    st.sidebar.markdown("<div class='um-side-title'>Filtres</div>", unsafe_allow_html=True)
    if st.session_state.critical_only:
        st.sidebar.info("Filtre actif : batterie strictement inférieure à 20 %.")
        battery = (0, 20)
    else:
        battery = st.sidebar.slider("Batterie (%)", 0, 100, (0, 100), step=1)
    range_km = st.sidebar.slider("Autonomie (km)", 0, 120, (0, 120), step=1)
    availability = st.sidebar.selectbox("Disponibilité", ["Tous", "Disponibles", "Indisponibles"])
    try:
        types = fetch("vehicle_types")
    except APIError:
        types = []
    vehicle_type = st.sidebar.selectbox("Type de véhicule", ["Tous", *types])
    period = st.sidebar.selectbox("Période de l'historique", list(PERIODS), index=1)

    st.sidebar.markdown("<div class='um-side-title'>Actualisation</div>",
                        unsafe_allow_html=True)
    auto = st.sidebar.toggle("Automatique (toutes les 60 s)", value=True)
    if st.sidebar.button("Actualiser maintenant", use_container_width=True,
                         icon=":material/refresh:"):
        fetch.clear()
        st.rerun()

    filters = Filters(
        battery_min=battery[0] if battery[0] > 0 else None,
        battery_max=battery[1] if battery[1] < 100 else None,
        range_min=range_km[0] if range_km[0] > 0 else None,
        range_max=range_km[1] if range_km[1] < 120 else None,
        available={"Tous": None, "Disponibles": True, "Indisponibles": False}[availability],
        vehicle_type=None if vehicle_type == "Tous" else vehicle_type,
    )
    st.sidebar.caption(
        "« Disponible » = ni désactivé ni réservé dans le flux GBFS : une estimation, "
        "pas une garantie de disponibilité commerciale."
    )
    return filters, PERIODS[period], auto


def kpi_row(kpis: dict) -> None:
    def tile(label: str, value: str, unit: str = "", kind: str = "") -> str:
        suffix = f"<small>{unit}</small>" if unit else ""
        return (f"<div class='um-kpi {kind}'><div class='l'>{label}</div>"
                f"<div class='v'>{value}{suffix}</div></div>")

    avg_battery = kpis["avg_battery"]
    avg_range = kpis["avg_range_km"]
    tiles = [
        tile("Véhicules", fmt_int(kpis["total"]), kind="accent"),
        tile("Disponibles", fmt_int(kpis["available"])),
        tile("Batterie moyenne", "—" if avg_battery is None else f"{avg_battery:.1f}",
             "" if avg_battery is None else "%"),
        tile("Critiques (< 20 %)", fmt_int(kpis["critical"]),
             kind="alert" if kpis["critical"] else ""),
        tile("Désactivés", fmt_int(kpis["disabled"])),
        tile("Réservés", fmt_int(kpis["reserved"])),
        tile("Autonomie moyenne", "—" if avg_range is None else f"{avg_range:.1f}",
             "" if avg_range is None else "km"),
    ]
    st.markdown(f"<div class='um-kpis'>{''.join(tiles)}</div>", unsafe_allow_html=True)


def points_deck(items: list[dict]) -> pdk.Deck:
    """Vue « Points » : un point lumineux par véhicule, cliquable."""
    data = pd.DataFrame(with_colors(items))
    data["glow"] = data["color"].apply(lambda rgb: [*rgb, 55])
    halo = pdk.Layer(
        "ScatterplotLayer", data=data, id="halo", get_position="[lon, lat]",
        get_fill_color="glow", get_radius=70, radius_min_pixels=5, radius_max_pixels=16,
    )
    core = pdk.Layer(
        "ScatterplotLayer", data=data, id="vehicules", get_position="[lon, lat]",
        get_fill_color="color", get_radius=26, radius_min_pixels=2.5, radius_max_pixels=8,
        pickable=True, auto_highlight=True, highlight_color=[255, 214, 10, 255],
    )
    return pdk.Deck(
        layers=[halo, core], map_style="dark",
        initial_view_state=pdk.ViewState(latitude=48.8566, longitude=2.3422, zoom=11.6,
                                         pitch=40, bearing=-12),
        tooltip={"html": "<b>{bike_id}</b><br/>Batterie : {battery_pct} %<br/>"
                         "Autonomie : {range_km} km", "style": TOOLTIP_STYLE},
    )


def relief_deck(items: list[dict]) -> pdk.Deck:
    """Vue « Relief 3D » : colonnes par quartier, hauteur = véhicules, couleur = batterie."""
    data = pd.DataFrame(grid_cells(items, cell_m=250))
    layer = pdk.Layer(
        "ColumnLayer", data=data, id="relief", get_position="[lon, lat]",
        get_elevation="count", elevation_scale=22, radius=105, disk_resolution=6,
        extruded=True, get_fill_color="color", pickable=True, auto_highlight=True,
        highlight_color=[255, 214, 10, 220],
    )
    return pdk.Deck(
        layers=[layer], map_style="dark",
        initial_view_state=pdk.ViewState(latitude=48.8466, longitude=2.3422, zoom=11.7,
                                         pitch=55, bearing=-20),
        tooltip={"html": "<b>{count}</b> véhicules dans ce quartier<br/>"
                         "Batterie moyenne : {avg_battery} %<br/>Critiques : {critical}",
                 "style": TOOLTIP_STYLE},
    )


def vehicle_map(items: list[dict], mode: str) -> str | None:
    """Carte des véhicules ; renvoie l'identifiant du véhicule cliqué (vue Points)."""
    if not items:
        st.info("Aucun véhicule ne correspond aux filtres.")
        return None
    deck = relief_deck(items) if mode == "Relief 3D" else points_deck(items)
    event = st.pydeck_chart(deck, on_select="rerun", selection_mode="single-object",
                            use_container_width=True, height=560, key=f"carte-{mode}")
    selected = (event.selection.objects or {}).get("vehicules") if event else None
    if selected:
        return selected[0].get("bike_id")
    return None


def style_fig(fig, height: int = 300):
    """Habillage commun des graphiques : fond transparent, grille discrète."""
    fig.update_layout(
        template="plotly_dark", height=height, paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)", margin=dict(l=6, r=6, t=40, b=6),
        font=dict(family="Inter, sans-serif", color="#A9ABB4", size=12),
        title=dict(font=dict(color="#ECECEF", size=14), x=0, xanchor="left"),
        hoverlabel=dict(bgcolor="#17181D", bordercolor="#2A2B31", font_color="#ECECEF"),
    )
    fig.update_xaxes(showgrid=False, linecolor="#2A2B31")
    fig.update_yaxes(gridcolor="#1F2026", zeroline=False)
    return fig


def vehicle_detail(bike_id: str | None, hours: int, mode: str) -> None:
    st.markdown("<div class='um-section'>Fiche du véhicule</div>", unsafe_allow_html=True)
    if not bike_id:
        hint = ("Passe en vue <b>Points</b> puis clique sur un véhicule pour afficher sa fiche."
                if mode == "Relief 3D" else
                "Clique sur un point de la carte pour afficher sa fiche.")
        st.markdown(f"<div class='um-empty'>{hint}</div>", unsafe_allow_html=True)
        return
    try:
        vehicle = fetch("vehicle", bike_id)
    except APIError as exc:
        st.error(str(exc))
        return
    level = vehicle.get("battery_level", "inconnu")
    color = LEVEL_HEX.get(level, "#8B8D97")

    def yes_no(value: bool) -> str:
        return "oui" if value else "non"
    rows = {
        "Type": escape(str(vehicle["vehicle_type"])),
        "Batterie": f"<b style='color:{color}'>{vehicle['battery_pct']} %</b>",
        "Autonomie": f"{vehicle['range_km']} km",
        "Disponible": yes_no(vehicle["is_available"]),
        "Désactivé": yes_no(vehicle["is_disabled"]),
        "Réservé": yes_no(vehicle["is_reserved"]),
        "Position": f"{vehicle['lat']:.5f}, {vehicle['lon']:.5f}",
        "Remontée": escape(fmt_time(vehicle.get("last_reported"))),
    }
    st.markdown(
        f"<div class='um-detail-id'>{escape(str(vehicle['bike_id']))}</div>"
        f"<span class='um-badge' style='color:{color};background:{color}22'>"
        f"Batterie {escape(level)}</span>"
        "<dl class='um-rows'>"
        + "".join(f"<dt>{key}</dt><dd>{value}</dd>" for key, value in rows.items())
        + "</dl>",
        unsafe_allow_html=True,
    )
    try:
        history = fetch("vehicle_history", bike_id, hours)["items"]
    except APIError as exc:
        st.caption(f"Historique indisponible : {exc}")
        return
    if history:
        frame = pd.DataFrame(history)
        frame["ingested_at"] = pd.to_datetime(frame["ingested_at"], utc=True).dt.tz_convert(
            "Europe/Paris")
        fig = px.line(frame, x="ingested_at", y="battery_pct", markers=True,
                      labels={"ingested_at": "", "battery_pct": "Batterie (%)"},
                      title="Historique de la batterie",
                      color_discrete_sequence=[ACCENT])
        st.plotly_chart(style_fig(fig, 230), use_container_width=True, config=PLOTLY_CONFIG)


def charts(filters: Filters, hours: int) -> None:
    left, middle, right = st.columns(3)
    with left.container(key="card-niveaux"):
        levels = fetch("battery_levels", filters)
        frame = pd.DataFrame({"niveau": list(levels), "véhicules": list(levels.values())})
        fig = px.bar(frame, x="niveau", y="véhicules", color="niveau",
                     color_discrete_map=LEVEL_HEX, title="Niveaux de batterie",
                     labels={"niveau": "", "véhicules": "Véhicules"})
        fig.update_traces(marker_line_width=0)
        fig.update_layout(showlegend=False, bargap=0.35)
        st.plotly_chart(style_fig(fig), use_container_width=True, config=PLOTLY_CONFIG)

    with middle.container(key="card-autonomies"):
        distribution = fetch("range_distribution", filters, 5)
        if distribution:
            frame = pd.DataFrame(distribution)
            frame["tranche"] = frame.apply(lambda r: f"{r.from_km:.0f}-{r.to_km:.0f}", axis=1)
            fig = px.bar(frame, x="tranche", y="count", title="Distribution des autonomies",
                         labels={"tranche": "Autonomie (km)", "count": "Véhicules"},
                         color_discrete_sequence=[ACCENT])
            fig.update_traces(marker_line_width=0, opacity=0.9)
            fig.update_layout(bargap=0.15)
            st.plotly_chart(style_fig(fig), use_container_width=True, config=PLOTLY_CONFIG)
        else:
            st.info("Aucune autonomie à afficher.")

    with right.container(key="card-statuts"):
        statuses = fetch("statuses", filters)
        frame = pd.DataFrame({"statut": list(STATUS_HEX),
                              "véhicules": [statuses["disponible"], statuses["reserve"],
                                            statuses["desactive"]]})
        fig = px.pie(frame, names="statut", values="véhicules", title="Répartition des statuts",
                     color="statut", color_discrete_map=STATUS_HEX, hole=0.62)
        fig.update_traces(textinfo="percent", marker_line_width=0, sort=False)
        fig.update_layout(legend=dict(orientation="h", y=-0.05, x=0.5, xanchor="center"))
        st.plotly_chart(style_fig(fig), use_container_width=True, config=PLOTLY_CONFIG)

    left, right = st.columns(2)
    history = fetch("history", hours)
    if not history:
        with left.container(key="card-historique-vide"):
            st.info("Pas encore d'historique sur la période choisie.")
        return
    frame = pd.DataFrame(history)
    frame["ingested_at"] = pd.to_datetime(frame["ingested_at"], utc=True).dt.tz_convert(
        "Europe/Paris")
    with left.container(key="card-historique-batterie"):
        fig = px.line(frame, x="ingested_at", y="avg_battery", markers=True,
                      title="Batterie moyenne de la flotte",
                      labels={"ingested_at": "", "avg_battery": "Batterie moyenne (%)"},
                      color_discrete_sequence=[ACCENT])
        fig.update_traces(line_width=2.5, marker_size=6)
        st.plotly_chart(style_fig(fig), use_container_width=True, config=PLOTLY_CONFIG)
    with right.container(key="card-historique-critiques"):
        fig = px.line(frame, x="ingested_at", y="critical", markers=True,
                      title="Véhicules critiques dans le temps",
                      labels={"ingested_at": "", "critical": "Véhicules < 20 %"},
                      color_discrete_sequence=[LEVEL_HEX["critique"]])
        fig.update_traces(line_width=2.5, marker_size=6)
        st.plotly_chart(style_fig(fig), use_container_width=True, config=PLOTLY_CONFIG)


def main() -> None:
    st.markdown(CSS, unsafe_allow_html=True)
    filters, hours, auto = sidebar()

    @st.fragment(run_every=60 if auto else None)
    def body() -> None:
        try:
            kpis = fetch("kpis", filters)
        except APIError as exc:
            header(None)
            st.error(f"Impossible de joindre l'API : {exc}")
            return
        header(kpis)
        if st.session_state.get("critical_only"):
            st.warning(f"Affichage des véhicules critiques uniquement : {kpis['total']} "
                       "véhicules sous 20 % de batterie.")
        kpi_row(kpis)

        items = fetch("vehicles", filters)["items"]
        map_col, detail_col = st.columns([3, 1])
        with map_col.container(key="card-carte"):
            title_col, mode_col = st.columns([2, 1], vertical_alignment="center")
            title_col.markdown("<div class='um-section'>Carte des véhicules</div>",
                               unsafe_allow_html=True)
            mode = mode_col.segmented_control(
                "Vue", MAP_MODES, default="Points", key="map_mode",
                label_visibility="collapsed") or "Points"
            selected = vehicle_map(items, mode)
            legend = ("hauteur = nombre de véhicules · couleur = batterie moyenne · "
                      "Ctrl + glisser pour pivoter" if mode == "Relief 3D" else
                      "Ctrl + glisser pour pivoter la vue")
            st.markdown(
                "<div class='um-legend'>"
                f"<span><i style='background:{LEVEL_HEX['critique']}'></i>critique (< 20 %)</span>"
                f"<span><i style='background:{LEVEL_HEX['faible']}'></i>faible (20 à 40 %)</span>"
                f"<span><i style='background:{LEVEL_HEX['correct']}'></i>correct (≥ 40 %)</span>"
                f"<span>{legend}</span></div>",
                unsafe_allow_html=True)
        with detail_col.container(key="card-fiche"):
            vehicle_detail(selected, hours, mode)

        if st.session_state.get("critical_only") and items:
            with st.container(key="card-a-recharger"):
                st.markdown("<div class='um-section'>Véhicules à recharger</div>",
                            unsafe_allow_html=True)
                table = pd.DataFrame(items)[["bike_id", "battery_pct", "range_km",
                                             "is_available", "lat", "lon"]].rename(columns={
                    "bike_id": "Véhicule", "battery_pct": "Batterie (%)",
                    "range_km": "Autonomie (km)", "is_available": "Disponible",
                    "lat": "Latitude", "lon": "Longitude"})
                st.dataframe(table, use_container_width=True, hide_index=True)

        charts(filters, hours)

    body()


main()
