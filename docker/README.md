# Run the synthetic dashboard in Docker

From the repo root, with Docker and the Compose plugin available:

```sh
docker compose up --build --wait
```

Open [http://127.0.0.1:3000](http://127.0.0.1:3000). To use another port, set `WAPSI_PORT`, e.g. `WAPSI_PORT=43792 docker compose up --build --wait`. Stop it with `docker compose down`. The published port is loopback-only. The build regenerates the synthetic fixture eval and runs parser/detector and dashboard checks before starting. No API keys, cloud services, or real bank data are required at runtime. This is a local demo, not a hosted service or bank integration.
