# Aurora Edge

Периферийная видеоаналитика на ОС «Аврора»: YOLOv8n (ONNX, OpenCV DNN), режимы оптимизации передачи M1–M6 и Σ, сравнение с эталоном B0 (cloud offload).

## Структура

| Каталог | Назначение |
|---------|------------|
| `aurora/` | Приложение `ru.petrsu.auroraedge` (C++/Qt/QML) |
| `host/` | Стенд: мост камеры, сервер, автоматические прогоны |
| `edge/yolo_onnx.py` | Инференс YOLO для режима B0 на сервере |
| `assets/` | Каноническая тестовая сцена §7.1 |
| `metrics/full_experiment/exp_20260604_233940/` | Итоговые агрегированные результаты |

## Быстрый старт

```bash
pip install -r host/requirements.txt
pip install -r edge/requirements.txt
python scripts/download_yolov8n_onnx.py   # если models/yolov8n.onnx нет
```

Подробнее: **[ИНСТРУКЦИЯ.md](ИНСТРУКЦИЯ.md)** — запуск с GUI и без (`--benchmark`), сборка RPM, эксперименты.

## Сборка на «Авроре»

См. `aurora/README.md` и `aurora/OPENCV_DNN.md` (OpenCV из исходников, Aurora SDK 5.2).
