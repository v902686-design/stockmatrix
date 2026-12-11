# StockMatrix mobile (Flutter)

A phone client for the same API the web app uses. Sign-in, roles, consent and the Standard / Premium / Admin wording rules all come from the server, so the two apps always agree.

**Included:** Google sign-in, consent, Market, Stock Research (Overview, Fundamental, Technical, Shareholding, Quarterly results, AI summary, My holding, levels, plan), price chart with touch tooltip and % measure, Watchlists, Account.
**Not yet:** Screeners, Sectors, Trade Planner, Admin (use the web app), PDF download.

## One-time setup

1. Install Flutter: https://docs.flutter.dev/get-started/install (macOS: choose iOS and/or Android).
2. In this folder run `flutter create . --project-name stockmatrix --org in.stockmatrix` once. It generates the `android/` and `ios/` folders and leaves `lib/` and `pubspec.yaml` as they are.
3. `flutter pub get`

## Run against your laptop

Start the API as usual (`uvicorn api.asgi:app --port 8000`, with `API_DEV_AUTH=1 STOCKMATRIX_DEV_ADMIN=1` for the guest button), then:

```
# Android emulator (10.0.2.2 is the emulator's name for your laptop)
flutter run --dart-define=API_BASE=http://10.0.2.2:8000

# iOS simulator
flutter run --dart-define=API_BASE=http://127.0.0.1:8000
```

On the API side nothing changes. A physical phone needs your laptop's LAN address (`http://192.168.x.x:8000`) and `uvicorn ... --host 0.0.0.0`. Android blocks plain `http` by default in release builds, which is fine for debug runs.

## Google sign-in on a phone

The server already verifies Google ID tokens. The phone needs its own Google OAuth clients **in the same Google Cloud project** as the web client:

1. Create a **Web application** client (you already have one for the web app). Its client ID is the *server client ID*. Make sure it is in the server's `GOOGLE_CLIENT_IDS`.
2. **Android:** create an *Android* client with package name `in.stockmatrix.stockmatrix` and your debug SHA-1 (`cd android && ./gradlew signingReport`).
3. **iOS:** create an *iOS* client with bundle ID `in.stockmatrix.stockmatrix`. Add its reversed client ID as a URL scheme in `ios/Runner/Info.plist` and set `GIDClientID` as described in the google_sign_in package docs.
4. Run with `--dart-define=GOOGLE_SERVER_CLIENT_ID=<web client id>` (or leave it out and the app uses the first ID the server publishes in `/config`).

## Tests

`flutter test` runs the number-format, score-band, chart-touch maths and API-client tests. They need no device.

## How the chart works on a phone

- Drag a finger along the line: a tooltip shows the date, price and both averages.
- Press and hold, then drag: a badge shows the % change from where you pressed to where you stop. It stays until you tap or drag again.
