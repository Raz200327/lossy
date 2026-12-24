# Third-party assets

These assets are served from `server/static/vendor` and included in the standalone sample. Their license notices are alongside them. The sample builder embeds copies of the notices.

| Asset | Source | License notice |
| --- | --- | --- |
| Chart.js 4.6.3 | [chart.js](https://www.npmjs.com/package/chart.js) UMD build | [MIT](server/static/vendor/CHART-LICENSE.md) |
| @kurkle/color 0.6.6 | [@kurkle/color](https://www.npmjs.com/package/@kurkle/color), included in the chart bundle | [MIT](server/static/vendor/COLOR-LICENSE) |
| Lucide 1.95.0 | [lucide](https://www.npmjs.com/package/lucide), selected vector paths | [ISC and MIT](server/static/vendor/LUCIDE-LICENSE) |
| Fraunces Variable Latin | [@fontsource-variable/fraunces 5.3.2](https://www.npmjs.com/package/@fontsource-variable/fraunces) | [SIL Open Font License](server/static/vendor/FRAUNCES-LICENSE) |
| IBM Plex Mono Latin Medium | [@fontsource/ibm-plex-mono 5.3.2](https://www.npmjs.com/package/@fontsource/ibm-plex-mono) | [SIL Open Font License](server/static/vendor/PLEX-LICENSE) |
| Inter Variable Latin | [@fontsource-variable/inter 5.3.2](https://www.npmjs.com/package/@fontsource-variable/inter) | [SIL Open Font License](server/static/vendor/INTER-LICENSE) |
| @noble/hashes 2.5.1 | [@noble/hashes](https://www.npmjs.com/package/@noble/hashes), SHA-256 bundled by esbuild | [MIT](server/static/vendor/NOBLE-LICENSE) |

The server's Python packages are listed in `requirements.txt`. The SDK declares its dependency in `client/pyproject.toml`. PostgreSQL and cloudflared are fetched as container images at deployment.
