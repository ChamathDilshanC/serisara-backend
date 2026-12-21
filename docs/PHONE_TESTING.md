# Testing with a phone in your Wi-Fi

How a phone reaches the backend on your Windows laptop. Nothing is deployed for this. Building and installing the app, and the list of tests, are in the [mobile repository](https://github.com/ChamathDilshanC/serisara-mobile/blob/main/docs/PHONE_TEST_PLAN.md).

Without a laptop, use the app in mock mode, which needs no backend.

## 1. Use local values

`.env` must hold the local values of [.env.example](../.env.example). **If yours holds values of a hosted project, such as `ENV=production`, rename it to `.env.hosted` first**, then copy the example. Git ignores both names. Otherwise you test against the hosted project.

Keep `SUPABASE_URL=http://127.0.0.1:55321`, although the phone uses another address. The local Auth service writes this address into every token, whichever way it is reached, and the API compares it.

| Value | Where it comes from |
| --- | --- |
| `SUPABASE_SERVICE_ROLE_KEY` | `npx supabase status` |
| `GEOAPIFY_API_KEY` | A real key is needed only for place search and routes. The free plan cannot cause a bill; see [deployment](DEPLOYMENT.md#setup-by-hand), step 4. With a placeholder, these two functions report an error and everything else works |

## 2. Start everything

```powershell
npx supabase start
docker compose up -d --wait
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
```

`0.0.0.0` means that other devices may connect, not only this laptop. The app shows the curated places of the migrations. For the sample places and the offline region, publish them once as described in the [README](../README.md#run-it-locally).

## 3. Find the address of the laptop

```powershell
ipconfig
```

Take the **IPv4 Address** under "Wireless LAN adapter Wi-Fi", for example `192.168.1.20`. Ignore the adapters with `vEthernet` or `WSL` in their name. The router can give the laptop another address after a restart, so check it again when the phone cannot connect.

## 4. Let the phone through the firewall

When Uvicorn starts for the first time, Windows asks whether Python may communicate on networks. Tick **Private networks** only and allow it. Docker and Node.js (Metro, the server for the app's code) ask the same question once.

If no question appears or you refused it earlier:

1. Settings, Network & internet, Wi-Fi, properties of your network: choose **Private network**.
2. Windows Security, Firewall & network protection, **Allow an app through firewall**: tick "Private" for Python, Docker Desktop Backend and Node.js. Windows blocks a program for which it has a refused entry, so change that entry instead of adding another.

| Port | Service | Needed by |
| --- | --- | --- |
| 8000 | API | Phone |
| 55321 | Supabase Auth and data | Phone |
| 8081 | Metro | Phone, with a development build |
| 55324 | Inbox for sign-in emails | Laptop only |

## 5. Check it from the phone

Connect the phone to the same Wi-Fi, not to a guest network, and open these addresses in its browser, with your own IP address:

| Address | Expected |
| --- | --- |
| `http://192.168.1.20:8000/v1/health` | A short text with `ok` |
| `http://192.168.1.20:55321/auth/v1/health` | A short text with `GoTrue` |

Only then start the app. Its `.env` needs the same IP address:

```text
EXPO_PUBLIC_API_MODE=live
EXPO_PUBLIC_API_URL=http://192.168.1.20:8000
EXPO_PUBLIC_SUPABASE_URL=http://192.168.1.20:55321
EXPO_PUBLIC_SUPABASE_ANON_KEY=<publishable key from "npx supabase status">
```

There is **no `/v1`** at the end: the app adds it.

## Good to know

- Sign-in codes are not sent to a real mailbox. Read them on the laptop at <http://127.0.0.1:55324>.
- Sign-in with Google does not work this way: it needs a client in Google Cloud, and Google does not accept an IP address as the return address.
- Photos that you add to the local Storage do not appear on the phone, because their links contain `127.0.0.1`. The places have no photos yet.
- The connection is plain HTTP, and the local database has a well-known password. Do this at home only, never in a café or an office.
- When you are done: Ctrl+C for Uvicorn, then `npx supabase stop` and `docker compose stop`.

## What has been checked

**Verified** on 2026-12-17 from the laptop itself: sign-in with a code through the laptop's Wi-Fi address, and an API request with that token. **Not verified:** a connection from a real phone, and the steps in the Windows settings.
