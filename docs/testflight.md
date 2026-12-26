# TestFlight

[`testflight.yml`](../.github/workflows/testflight.yml) builds the iPhone and iPad app, signs it, checks the signature and uploads it to App Store Connect. The method comes from [Metocast](https://github.com/church-helpers-hungary/metocast).

## Set up once

1. **Bundle ID:** in the Apple Developer portal, under Identifiers, register `hu.nyiregyhazimetodista.biblesearch`.
2. **App:** in [App Store Connect](https://appstoreconnect.apple.com) → Apps → **+** → New App, choose iOS and that bundle ID.
3. **Testers:** open the app → TestFlight → Internal Testing, add a group with **automatic distribution** on, and add the testers.
4. **Secrets:** in this repository, under Settings → Secrets and variables → Actions, add the five below. They can be the same values Metocast uses, but GitHub never shows a saved secret, so they must be entered again.

| Secret | Value |
|---|---|
| `APPSTORE_CERTIFICATE_P12` | Keychain Access → My Certificates → *Apple Distribution* → export as `.p12`, then `base64 -i cert.p12` |
| `APPSTORE_CERTIFICATE_PASSWORD` | the password of that `.p12` |
| `APPSTORE_API_KEY` | the text of the `.p8` file from App Store Connect → Users and Access → Integrations → Team Keys, access *Admin*. It can be downloaded only once |
| `APPSTORE_API_KEY_ID` | the key's ID |
| `APPSTORE_API_ISSUER_ID` | the issuer ID above the keys table |

The team is set as `DEVELOPMENT_TEAM` in [`apple/project.yml`](../apple/project.yml).

## Release a build

```bash
git tag v1.0.0 && git push origin v1.0.0
```

The tag becomes the version and the upload time becomes the build number. To upload without a new tag, use Actions → TestFlight → Run workflow. Internal testers need no App Review. A build expires after 90 days.

## Before a public App Store release

- Write a privacy policy and fill in App Privacy. The API receives the search text and caches results for up to a day, so check whether that counts as collected data.
- Get permission for the copyrighted translations the app shows ([list](method/01-data-sources.md#texts)).

The Mac app is not on TestFlight. It would need the App Sandbox and an installer certificate.
