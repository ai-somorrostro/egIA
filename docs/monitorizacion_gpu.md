# GPU monitoring in Elasticsearch

The `storage/elastic/gpu_metrics.py` collector runs `nvidia-smi` on `clusteregia` and writes one sample per GPU every 30 seconds to `egia-gpu-metrics`. It creates the index if needed. Fields include utilization, memory, temperature, power draw/limit, fan speed, and clock rates. Unsupported `nvidia-smi` values are stored as `null`.

## Persistent service setup

The service uses `ES_HOSTS` or `ES_NODE_1_HOST`/`ES_NODE_2_HOST`/`ES_NODE_3_HOST`, together with `ES_HTTP_PORT`, `ES_SCHEME`, authentication (`ES_API_KEY` or `ES_USERNAME` and `ES_PASSWORD`), and TLS settings (`ES_CA_CERT_PATH`, `ES_SSL_ASSERT_FINGERPRINT`, or `ES_VERIFY_TLS`) from the repository `.env`. Do not copy credentials into the systemd unit or source code.

Install the user service from the repository root:

```bash
mkdir -p ~/.config/systemd/user
cp storage/elastic/systemd/egia-gpu-metrics.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now egia-gpu-metrics.service
systemctl --user status egia-gpu-metrics.service --no-pager
journalctl --user -u egia-gpu-metrics.service -f
```

To keep the service running after logout and start it after reboot, an administrator must enable lingering once for the account:

```bash
sudo loginctl enable-linger "$USER"
loginctl show-user "$USER" -p Linger
```

The process restarts if it exits. Temporary GPU or Elasticsearch errors are logged to the journal and retried on the next cycle. To stop it and disable automatic startup:

```bash
systemctl --user disable --now egia-gpu-metrics.service
```

For a manual one-sample validation, run from a shell where the `ES_*` variables are exported:

```bash
python3 -m storage.elastic.gpu_metrics --once
```

In Kibana, create a data view for `egia-gpu-metrics*` and select `@timestamp` as the time field. No ILM retention policy is configured; documents remain in the index until a retention policy is decided.

## TLS setup on clusteregia

Keep the public Elasticsearch CA certificate outside the repository, for example at `~/certs/es-http-ca.crt`. The service can use a separate environment file and systemd drop-in so the repository `.env` does not need to be changed:

```bash
mkdir -p ~/certs ~/.config/systemd/user/egia-gpu-metrics.service.d
chmod 644 ~/certs/es-http-ca.crt
cat > ~/certs/egia-gpu-metrics.env <<'EOF'
ES_CA_CERT_PATH=/home/ibaig1/certs/es-http-ca.crt
ES_VERIFY_TLS=true
ES_SSL_ASSERT_FINGERPRINT=
EOF
chmod 600 ~/certs/egia-gpu-metrics.env
cat > ~/.config/systemd/user/egia-gpu-metrics.service.d/tls.conf <<'EOF'
[Service]
EnvironmentFile=/home/ibaig1/certs/egia-gpu-metrics.env
EOF
systemctl --user daemon-reload
systemctl --user restart egia-gpu-metrics.service
```

Clear `ES_SSL_ASSERT_FINGERPRINT` in this service-specific environment file when using CA validation; a stale pinned fingerprint takes precedence over the CA and can fail when Elasticsearch nodes have different certificates. TLS verification remains enabled.
