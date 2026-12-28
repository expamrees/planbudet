"use client";

import { useRef, useState } from "react";
import { nearbyActive, noNearbyFilter, verifiedPlaces, type NearbyFilter } from "../lib/nearby";
import { allowsVenue, type AgePreference } from "../lib/age-preference";

const placesByName = verifiedPlaces.toSorted((a, b) => a.name.localeCompare(b.name, "ru"));

export function NearbyFilterControl({ value, onChange, age }: {
  value: NearbyFilter;
  onChange: (value: NearbyFilter) => void;
  age?: AgePreference;
}) {
  const places = placesByName.filter(place => allowsVenue(place.venue ?? place.name, age));
  const districts = [...new Set(places.map(place => place.district))].sort();
  const [message, setMessage] = useState("");
  const request = useRef(0);

  function update(next: NearbyFilter) {
    request.current++;
    setMessage("");
    onChange(next);
  }

  function locate() {
    const id = ++request.current;
    const unavailable = () => {
      if (id === request.current) setMessage("Местоположение недоступно. Выберите точку или район.");
    };
    if (!navigator.geolocation) return unavailable();
    setMessage("Определяем местоположение…");
    navigator.geolocation.getCurrentPosition(({ coords }) => {
      if (id === request.current) update({
        ...value, origin: { latitude: coords.latitude, longitude: coords.longitude },
      });
    }, unavailable, { timeout: 8000 });
  }

  return <details className="g-nearby-filter">
    <summary>События рядом{nearbyActive(value) ? " · фильтр включён" : ""}</summary>
    <div className="g-nearby-options">
      <button type="button" onClick={locate}>Рядом со мной</button>
      <label>Или точка отсчёта
        <select value={value.origin ? places.findIndex(place =>
          place.latitude === value.origin?.latitude && place.longitude === value.origin?.longitude) : ""}
          onChange={event => update({ ...value, origin: event.target.value ? places[Number(event.target.value)] : null })}>
          <option value="">Выберите площадку</option>
          <option value="-1" disabled hidden>Моё местоположение</option>
          {places.map((place, index) => <option key={`${place.host}:${place.name}`} value={index}>{place.name} · {place.address}</option>)}
        </select>
      </label>
      <label>Радиус
        <select value={value.radius} onChange={event => update({ ...value, radius: Number(event.target.value) })}>
          {[1, 5, 10].map(radius => <option key={radius} value={radius}>{radius} км</option>)}
        </select>
      </label>
      {value.origin && <label>
        <span><input type="checkbox" checked={Boolean(value.nearestFirst)}
          onChange={event => update({ ...value, nearestFirst: event.target.checked })} /> Сначала ближе в каждом дне</span>
      </label>}
      <fieldset><legend>Районы</legend>
        {districts.map(district => <label key={district}>
          <input type="checkbox" checked={value.districts.includes(district)} onChange={event => update({
            ...value, districts: event.target.checked ? [...value.districts, district] : value.districts.filter(item => item !== district),
          })} /> {district}
        </label>)}
      </fieldset>
      {(nearbyActive(value) || message) && <button type="button" onClick={() => update(noNearbyFilter)}>Очистить место</button>}
    </div>
    {message && <p role="status">{message}</p>}
    <p>Площадок с проверенным адресом: {places.length}. Расстояние считается по прямой.</p>
  </details>;
}
