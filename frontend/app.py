"""Tableau de bord métier — supervision de la flotte Dott à Paris (Streamlit).

Toutes les données viennent de l'API FastAPI (variable API_URL). Rien n'est codé en dur.
Lancer en local : streamlit run frontend/app.py
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import plotly.express as px
import pydeck as pdk
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from frontend.api_client import APIClient, APIError, Filters, with_colors  # noqa: E402

st.set_page_config(page_title="Urban Mobility — Dott Paris", page_icon="🚲", layout="wide")

LEVEL_HEX = {"critique": "#dc2626", "faible": "#f59e0b", "correct": "#16a34a"}
PERIODS = {"6 heures": 6, "24 heures": 24, "3 jours": 72, "7 jours": 168}


@st.cache_resource
def client() -> APIClient:
    return APIClient()


@st.cache_data(ttl=20, show_spinner=False)
def fetch(method: str, *args):
    return getattr(client(), method)(*args)


def fmt_time(value: str | None) -> str:
    if not value:
        return "aucune collecte"
    moment = pd.Timestamp(value).tz_convert("Europe/Paris")
    age = datetime.now(timezone.utc) - moment.to_pydatetime()
    minutes = int(age.total_seconds() // 60)
    return f"{moment:%d/%m/%Y %H:%M:%S} (il y a {minutes} min)"


def weather_text(weather: dict | None) -> str:
    if not weather:
        return " · météo : pas encore relevée"

    def show(key: str, unit: str) -> str:
        value = weather.get(key)
        return "—" if value is None else f"{value:g} {unit}"
    return (f" · Paris : {show('temperature', '°C')}, humidité {show('humidity', '%')}, "
            f"pluie {show('precipitation', 'mm')}, vent {show('wind_speed', 'km/h')} "
            f"(relevé du {pd.Timestamp(weather['observed_at']).tz_convert('Europe/Paris'):%H:%M})")


def sidebar() -> tuple[Filters, int, bool]:
    st.sidebar.header("Filtres")
    if "critical_only" not in st.session_state:
        st.session_state.critical_only = False

    label = ("✅ Voir toute la flotte" if st.session_state.critical_only
             else "🔴 Véhicules critiques (< 20 %)")
    if st.sidebar.button(label, use_container_width=True, type="primary"):
        st.session_state.critical_only = not st.session_state.critical_only
        st.rerun()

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

    st.sidebar.header("Actualisation")
    auto = st.sidebar.toggle("Automatique (toutes les 60 s)", value=True)
    if st.sidebar.button("🔄 Actualiser maintenant", use_container_width=True):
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
    cols = st.columns(7)
    cols[0].metric("Véhicules", f"{kpis['total']:,}".replace(",", " "))
    cols[1].metric("Disponibles", f"{kpis['available']:,}".replace(",", " "))
    cols[2].metric("Batterie moyenne",
                   "—" if kpis["avg_battery"] is None else f"{kpis['avg_battery']:.1f} %")
    cols[3].metric("Critiques (< 20 %)", kpis["critical"])
    cols[4].metric("Désactivés", kpis["disabled"])
    cols[5].metric("Réservés", kpis["reserved"])
    cols[6].metric("Autonomie moyenne",
                   "—" if kpis["avg_range_km"] is None else f"{kpis['avg_range_km']:.1f} km")


def vehicle_map(items: list[dict]) -> str | None:
    """Carte des véhicules ; renvoie l'identifiant du véhicule cliqué."""
    if not items:
        st.info("Aucun véhicule ne correspond aux filtres.")
        return None
    data = pd.DataFrame(with_colors(items))
    layer = pdk.Layer(
        "ScatterplotLayer", data=data, id="vehicules", get_position="[lon, lat]",
        get_fill_color="color", get_radius=35, radius_min_pixels=3, radius_max_pixels=10,
        pickable=True, auto_highlight=True,
    )
    deck = pdk.Deck(
        layers=[layer], map_style="light",
        initial_view_state=pdk.ViewState(latitude=48.8566, longitude=2.3522, zoom=11.3),
        tooltip={"text": "{bike_id}\nBatterie : {battery_pct} %\nAutonomie : {range_km} km"},
    )
    event = st.pydeck_chart(deck, on_select="rerun", selection_mode="single-object",
                            use_container_width=True, height=520, key="carte")
    selected = (event.selection.objects or {}).get("vehicules") if event else None
    if selected:
        return selected[0].get("bike_id")
    return None


def vehicle_detail(bike_id: str | None, hours: int) -> None:
    st.subheader("Fiche du véhicule")
    if not bike_id:
        st.caption("Clique sur un point de la carte pour afficher sa fiche.")
        return
    try:
        vehicle = fetch("vehicle", bike_id)
    except APIError as exc:
        st.error(str(exc))
        return
    level = vehicle.get("battery_level", "inconnu")
    st.markdown(
        f"**{vehicle['bike_id']}**  \n"
        f"Type : {vehicle['vehicle_type']}  \n"
        f"Batterie : <span style='color:{LEVEL_HEX.get(level, '#777')}'>"
        f"**{vehicle['battery_pct']} %** ({level})</span>  \n"
        f"Autonomie : {vehicle['range_km']} km  \n"
        f"Disponible : {'oui' if vehicle['is_available'] else 'non'}"
        f" · désactivé : {'oui' if vehicle['is_disabled'] else 'non'}"
        f" · réservé : {'oui' if vehicle['is_reserved'] else 'non'}  \n"
        f"Position : {vehicle['lat']:.5f}, {vehicle['lon']:.5f}  \n"
        f"Dernière remontée : {fmt_time(vehicle.get('last_reported'))}",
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
                      title="Batterie du véhicule (historique Cassandra)")
        fig.update_layout(height=260, margin=dict(l=10, r=10, t=40, b=10))
        st.plotly_chart(fig, use_container_width=True)


def charts(filters: Filters, hours: int) -> None:
    left, right = st.columns(2)
    levels = fetch("battery_levels", filters)
    frame = pd.DataFrame({"niveau": list(levels), "véhicules": list(levels.values())})
    fig = px.bar(frame, x="niveau", y="véhicules", color="niveau",
                 color_discrete_map=LEVEL_HEX, title="Répartition des niveaux de batterie")
    fig.update_layout(showlegend=False, height=320)
    left.plotly_chart(fig, use_container_width=True)

    distribution = fetch("range_distribution", filters, 5)
    if distribution:
        frame = pd.DataFrame(distribution)
        frame["tranche"] = frame.apply(lambda r: f"{r.from_km:.0f}-{r.to_km:.0f}", axis=1)
        fig = px.bar(frame, x="tranche", y="count", title="Distribution des autonomies (km)",
                     labels={"tranche": "Autonomie (km)", "count": "Véhicules"})
        fig.update_layout(height=320)
        right.plotly_chart(fig, use_container_width=True)

    left, right = st.columns(2)
    history = fetch("history", hours)
    if history:
        frame = pd.DataFrame(history)
        frame["ingested_at"] = pd.to_datetime(frame["ingested_at"], utc=True).dt.tz_convert(
            "Europe/Paris")
        fig = px.line(frame, x="ingested_at", y="avg_battery", markers=True,
                      title="Évolution de la batterie moyenne (flotte entière)",
                      labels={"ingested_at": "", "avg_battery": "Batterie moyenne (%)"})
        fig.update_layout(height=320)
        left.plotly_chart(fig, use_container_width=True)
        fig = px.line(frame, x="ingested_at", y="critical", markers=True,
                      title="Évolution du nombre de véhicules critiques",
                      labels={"ingested_at": "", "critical": "Véhicules < 20 %"},
                      color_discrete_sequence=[LEVEL_HEX["critique"]])
        fig.update_layout(height=320)
        right.plotly_chart(fig, use_container_width=True)
    else:
        left.info("Pas encore d'historique sur la période choisie.")

    statuses = fetch("statuses", filters)
    frame = pd.DataFrame({"statut": ["Disponible", "Réservé", "Désactivé"],
                          "véhicules": [statuses["disponible"], statuses["reserve"],
                                        statuses["desactive"]]})
    fig = px.pie(frame, names="statut", values="véhicules", title="Répartition des statuts",
                 color="statut", color_discrete_map={"Disponible": "#16a34a",
                                                     "Réservé": "#2563eb",
                                                     "Désactivé": "#6b7280"})
    fig.update_layout(height=320)
    st.plotly_chart(fig, use_container_width=True)


def main() -> None:
    st.title("🚲 Real-Time Urban Mobility Intelligence")
    filters, hours, auto = sidebar()

    @st.fragment(run_every=60 if auto else None)
    def body() -> None:
        try:
            kpis = fetch("kpis", filters)
        except APIError as exc:
            st.error(f"Impossible de joindre l'API : {exc}")
            return
        meteo = weather_text(kpis.get("weather"))
        st.caption(f"Dernière ingestion : **{fmt_time(kpis.get('last_ingestion'))}**{meteo}")
        if st.session_state.get("critical_only"):
            st.warning(f"Affichage des véhicules critiques uniquement : {kpis['total']} "
                       "véhicules sous 20 % de batterie.")
        kpi_row(kpis)

        items = fetch("vehicles", filters)["items"]
        map_col, detail_col = st.columns([3, 1])
        with map_col:
            st.subheader("Carte des véhicules")
            st.caption("🔴 critique (< 20 %) · 🟠 faible (20 à 40 %) · 🟢 correct (≥ 40 %)")
            selected = vehicle_map(items)
        with detail_col:
            vehicle_detail(selected, hours)

        if st.session_state.get("critical_only") and items:
            st.subheader("Liste des véhicules à recharger")
            table = pd.DataFrame(items)[["bike_id", "battery_pct", "range_km", "is_available",
                                         "lat", "lon"]].rename(columns={
                "bike_id": "Véhicule", "battery_pct": "Batterie (%)", "range_km": "Autonomie (km)",
                "is_available": "Disponible", "lat": "Latitude", "lon": "Longitude"})
            st.dataframe(table, use_container_width=True, hide_index=True)

        charts(filters, hours)

    body()


main()
