#!/usr/bin/env python3
"""Genera grafana/vix-dl.json, la dashboard Grafana di vix-dl (log in Loki, sorgente uid "loki").

Sul Raspberry va in ~/docker/grafana/data/grafana_provisioning/dashboards/json/ (vedi README del provisioning).
"""

import json
from pathlib import Path

DS = {"type": "loki", "uid": "loki"}
CLI = '{service_name="vix-dl", host=~"$host"}'
ANY = '{service_name=~"vix-dl.*", host=~"$host"}'
GUI = '{service_name="vix-dl-gui", host=~"$host"}'
SUMMARY = CLI + ' | event="summary"'
DL_LINE = CLI + r' |~ `^\[dl\] ` | regexp `(?P<mb>[0-9.]+) MB(?:\s+(?P<speed>[0-9.]+) MB/s)?`'

panels = []
next_id = 1


def panel(kind, title, x, y, w, h, targets, **extra):
    global next_id
    p = {"id": next_id, "type": kind, "title": title, "datasource": DS,
         "gridPos": {"x": x, "y": y, "w": w, "h": h},
         "targets": [{"refId": chr(65 + i), "datasource": DS, **t} for i, t in enumerate(targets)]}
    p.update(extra)
    next_id += 1
    panels.append(p)


def stat(title, x, expr, unit="none", color="blue", decimals=0, thresholds=None):
    steps = thresholds or [{"color": color, "value": None}]
    panel("stat", title, x, 0, 4, 4, [{"expr": expr, "queryType": "instant"}],
          fieldConfig={"defaults": {"unit": unit, "decimals": decimals, "noValue": "0",
                                    "color": {"mode": "thresholds"},
                                    "thresholds": {"mode": "absolute", "steps": steps}}, "overrides": []},
          options={"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                   "colorMode": "background", "graphMode": "none", "textMode": "value", "justifyMode": "center"})


def logs(title, x, y, w, h, expr, **opts):
    panel("logs", title, x, y, w, h, [{"expr": expr, "queryType": "range", "maxLines": 1000}],
          options={"showTime": True, "wrapLogMessage": True, "sortOrder": "Descending",
                   "enableLogDetails": True, "dedupStrategy": "none", "prettifyLogMessage": False, **opts})


# --- riga 1: numeri sull'intervallo scelto ---
def total(field):
    return f"sum(sum_over_time({SUMMARY} | unwrap {field} [$__range]))"


stat("Scaricati", 0, total("done"), color="green")
stat("Gia' presenti", 4, total("skipped"), color="text")
stat("Falliti", 8, total("failed"),
     thresholds=[{"color": "green", "value": None}, {"color": "red", "value": 1}])
stat("Esecuzioni", 12, f"sum(count_over_time({SUMMARY} [$__range]))", color="purple")
stat("Dati scaricati", 16, f"sum(sum_over_time({DL_LINE} | unwrap mb [$__range]))", unit="decmbytes",
     color="blue", decimals=1)
stat("Velocita' media", 20, f'avg(avg_over_time({DL_LINE} | speed!="" | unwrap speed [$__range]))',
     unit="MBs", color="blue", decimals=1)

# --- riga 2: andamento nel tempo ---
bars = {"custom": {"drawStyle": "bars", "fillOpacity": 80, "lineWidth": 1, "stacking": {"mode": "normal"},
                   "barAlignment": 0, "showPoints": "never"}}


def color_override(name, color):
    return {"matcher": {"id": "byName", "options": name},
            "properties": [{"id": "color", "value": {"mode": "fixed", "fixedColor": color}}]}


panel("timeseries", "Episodi per esito", 0, 4, 12, 8, [
    {"expr": f"sum(sum_over_time({SUMMARY} | unwrap done [$__interval]))", "legendFormat": "scaricati"},
    {"expr": f"sum(sum_over_time({SUMMARY} | unwrap skipped [$__interval]))", "legendFormat": "gia' presenti"},
    {"expr": f"sum(sum_over_time({SUMMARY} | unwrap failed [$__interval]))", "legendFormat": "falliti"},
], interval="1h", fieldConfig={"defaults": {**bars, "unit": "none", "decimals": 0}, "overrides": [
    color_override("scaricati", "green"), color_override("gia' presenti", "text"),
    color_override("falliti", "red")]},
    options={"legend": {"displayMode": "list", "placement": "bottom"}, "tooltip": {"mode": "multi"}})

panel("timeseries", "Righe di log per livello", 12, 4, 12, 8, [
    {"expr": f"sum by (level) (count_over_time({ANY} [$__interval]))", "legendFormat": "{{level}}"},
], interval="1h", fieldConfig={"defaults": {**bars, "unit": "none", "decimals": 0}, "overrides": [
    color_override("info", "blue"), color_override("warning", "orange"), color_override("error", "red")]},
    options={"legend": {"displayMode": "list", "placement": "bottom"}, "tooltip": {"mode": "multi"}})

# --- riga 3: esiti ed errori ---
logs("Esiti dei download", 0, 12, 12, 10, CLI + r' |~ `^\[( ok |FAIL|skip)\]`')
logs("Errori e avvisi", 12, 12, 12, 10, '{service_name=~"vix-dl.*", host=~"$host", level=~"error|warning"}')

# --- riga 4: tutto ---
logs("Riepiloghi delle esecuzioni", 0, 22, 12, 8, SUMMARY)
logs("Eventi della GUI", 12, 22, 12, 8, GUI + ' | event!="count"')
logs("Tutti i log (filtro: Cerca)", 0, 30, 24, 14, ANY + ' |~ `(?i).*$search`')

dashboard = {
    "uid": "vix-dl",
    "title": "vix-dl",
    "tags": ["vix-dl", "loki"],
    "timezone": "browser",
    "editable": True,
    "refresh": "5m",  # il Pi e' gia' carico: ogni aggiornamento sono ~15 query
    "time": {"from": "now-7d", "to": "now"},
    "schemaVersion": 41,
    "graphTooltip": 1,
    "templating": {"list": [
        {"name": "host", "label": "Host", "type": "query", "datasource": DS,
         "query": {"refId": "host", "type": 1, "label": "host",
                   "stream": '{service_name=~"vix-dl.*"}'},
         "definition": "label_values(host)", "includeAll": True, "multi": True, "allValue": ".*",
         "current": {"text": "All", "value": "$__all"}, "refresh": 2, "sort": 1},
        {"name": "search", "label": "Cerca", "type": "textbox", "query": "", "current": {"text": "", "value": ""}},
    ]},
    "annotations": {"list": [{
        "name": "Download falliti", "datasource": DS, "enable": True, "iconColor": "red",
        "expr": CLI + r' |~ `^\[FAIL\]`', "titleFormat": "Download fallito", "textFormat": "{{__line__}}",
    }]},
    "panels": panels,
}

out = Path(__file__).with_name("vix-dl.json")
out.write_text(json.dumps(dashboard, indent=2, ensure_ascii=False) + "\n")
print(out)
