# Monitorizacion GPU

## Como encender

Desde `~/repo/egIA`:

```bash
systemctl --user enable --now egia-gpu-metrics.service
```

## Como comprobar que esta encendido

```bash
systemctl --user status egia-gpu-metrics.service --no-pager
journalctl --user -u egia-gpu-metrics.service -n 10 --no-pager
```

## Como apagar

Para detenerlo temporalmente:

```bash
systemctl --user stop egia-gpu-metrics.service
```

Para detenerlo y deshabilitar el arranque automatico:

```bash
systemctl --user disable --now egia-gpu-metrics.service
```
