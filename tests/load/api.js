/**
 * @file api.js
 * @description k6 load test: a mix of typical app requests against tests/load/server.py.
 * @author ChamathDilshanC
 * @created 2026-12-17
 * @lastModified 2026-12-17
 * @module tests/load/api
 */
import { check, sleep } from "k6";
import http from "k6/http";

const API = __ENV.API_URL || "http://host.docker.internal:8010";
const AUTH = __ENV.SUPABASE_URL || "http://host.docker.internal:55321";
const JSON_TYPE = { "Content-Type": "application/json" };
// The same few trips are requested again and again, so most route requests hit the cache.
const ROUTE_VARIANTS = 40;
const ENDPOINTS = ["nearby", "along_route", "route", "autocomplete", "trip_list", "trip_create", "trip_read"];

export const options = {
  scenarios: {
    app: {
      executor: "ramping-vus",
      stages: [
        { duration: "10s", target: 20 },
        { duration: "60s", target: 20 },
        { duration: "5s", target: 0 },
      ],
    },
  },
  thresholds: {
    checks: ["rate>0.99"],
    http_req_failed: ["rate<0.01"],
    // One threshold per endpoint makes k6 report each of them separately.
    ...Object.fromEntries(ENDPOINTS.map((name) => [`http_req_duration{name:${name}}`, ["p(95)<3000"]])),
  },
  summaryTrendStats: ["count", "p(50)", "p(95)", "p(99)", "max"],
};

/** Create one local user and return its access token. */
export function setup() {
  const body = JSON.stringify({ email: `load-${Date.now()}@example.test`, password: "local-load-test-1" });
  const response = http.post(`${AUTH}/auth/v1/signup`, body, {
    headers: { ...JSON_TYPE, apikey: __ENV.SUPABASE_PUBLISHABLE_KEY },
  });
  const token = response.json("access_token");
  if (!token) {
    throw new Error(`Sign-up failed with status ${response.status}`);
  }
  return { token };
}

/** One user action, followed by a short pause. */
export default function ({ token }) {
  const params = (name) => ({
    headers: { ...JSON_TYPE, Authorization: `Bearer ${token}`, "Accept-Encoding": "gzip" },
    tags: { name },
  });
  const expect = (response, status) => check(response, { "expected status": (r) => r.status === status });
  const lat = (6.2 + Math.random() * 2.5).toFixed(4);
  const lng = (80.0 + Math.random() * 1.4).toFixed(4);
  const action = Math.random();

  if (action < 0.3) {
    expect(http.get(`${API}/v1/discover/nearby?lat=${lat}&lng=${lng}`, params("nearby")), 200);
  } else if (action < 0.4) {
    const line = encodeURIComponent("k}gi@o{lfNsw`@outAgfd@sd`A");
    expect(http.get(`${API}/v1/discover/along-route?polyline=${line}&buffer_m=5000`, params("along_route")), 200);
  } else if (action < 0.6) {
    const body = JSON.stringify({
      origin: { lat: 6.9271, lng: 79.8612 },
      destination: { lat: 7.0 + Math.floor(Math.random() * ROUTE_VARIANTS) / 100, lng: 80.6 },
    });
    expect(http.post(`${API}/v1/routes/compute`, body, params("route")), 200);
  } else if (action < 0.75) {
    const query = ["ella", "kandy", "galle", "sigiriya", "mirissa"][Math.floor(Math.random() * 5)];
    expect(http.get(`${API}/v1/places/autocomplete?q=${query}`, params("autocomplete")), 200);
  } else if (action < 0.9) {
    expect(http.get(`${API}/v1/trips`, params("trip_list")), 200);
  } else {
    const stops = [
      { label: "Colombo", lat: 6.9271, lng: 79.8612 },
      { label: "Kandy", lat: 7.2906, lng: 80.6337 },
      { label: "Ella", lat: 6.8667, lng: 81.0466 },
    ];
    const created = http.post(`${API}/v1/trips`, JSON.stringify({ title: "Load", stops }), params("trip_create"));
    expect(created, 201);
    if (created.status === 201) {
      expect(http.get(`${API}/v1/trips/${created.json("id")}`, params("trip_read")), 200);
    }
  }
  sleep(0.1 + Math.random() * 0.3);
}
