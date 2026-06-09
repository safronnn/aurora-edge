# Сборка OpenCV (с модулем dnn) из исходников для ОС «Аврора»

В репозитории Аврора 5.2 **нет** пакета `opencv-devel` (подтверждено логом сборки:
`No provider of 'opencv-devel' found`). Официальный способ — собрать OpenCV
из исходников внутри проекта и положить `.so` в RPM:
https://developer.auroraos.ru/doc/5.1.6/software_development/guides/cpp_api/opencv_connection

ОТЛИЧИЯ нашего случая от доки:
- Доке нужен только `core,imgcodecs`; нам для YOLO нужны `core,imgproc,imgcodecs,dnn`.
- Модуль `dnn` требует **protobuf** (для импорта ONNX) — в доке он ОТКЛЮЧЁН,
  у нас ВКЛЮЧЁН (`WITH_PROTOBUF=ON`, `BUILD_PROTOBUF=ON`).
- Система сборки — **qmake** (CMake этим методом не используется).

Реалистично: первая сборка OpenCV с dnn+protobuf — 40+ минут, пакет крупнее.
Если не успеваете — «Вариант А» (клиент к хост-edge, без OpenCV), см. README.md.

В этом репозитории уже подготовлены под Путь 1:
- `ru.petrsu.auroraedge.pro` — блок `[OPENCV]` с dnn/imgproc, INCLUDEPATH, LIBS, rpath;
- `rpm/ru.petrsu.auroraedge.spec` — секция `%build` со сборкой OpenCV;
- `src/`, `qml/` — код приложения (не зависит от системы сборки).


## Раскладка проекта (single-project)

```
aurora/
  ru.petrsu.auroraedge.pro          основной qmake-проект (TARGET, CONFIG+=auroraapp, блок [OPENCV])
  rpm/ru.petrsu.auroraedge.spec     сборка OpenCV (%build) + приложение
  ru.petrsu.auroraedge.desktop
  src/  main.cpp, detector.h, detector.cpp
  qml/  ru.petrsu.auroraedge.qml, pages/MainPage.qml, cover/CoverPage.qml
  icons/108x108/apps/ru.petrsu.auroraedge.png   (добавить)
  models/yolov8n.onnx               (скопировать из ../../models/)
  images/test.jpg                   (добавить кадр с объектами COCO)
  opencv/opencv/                    (распаковать исходники OpenCV 4.x)
```


## Шаги

1. **Исходники OpenCV.** Скачать архив «Source Code» OpenCV 4.x (нужен ONNX-импортёр).
   Распаковать так, чтобы было `opencv/opencv/CMakeLists.txt` (тег версии из имени убрать).

2. **Ресурсы.** Скопировать модель в `models/yolov8n.onnx`, положить `images/test.jpg`
   и иконку `icons/108x108/apps/ru.petrsu.auroraedge.png`.

3. **Открыть проект** `ru.petrsu.auroraedge.pro` в Аврора IDE, Kit — таргет эмулятора.

4. **Запустить qmake**: вкладка «Сборка» → «Запустить qmake».

5. **Сборка** (RPM): первая займёт 40+ мин из-за компиляции OpenCV. Затем Run в эмуляторе.

6. В приложении: потянуть вниз → «Запустить детекцию».


## Если создаёте проект из шаблона IDE

Шаблон сгенерирует корректные desktop/icons/deploy под вашу версию SDK. Тогда
достаточно:
1. заменить сгенерированные `src/` и `qml/` нашими;
2. добавить в конец `.pro` блок между маркерами `[OPENCV]` из нашего `.pro`;
3. перенести секцию `%build` (сборка OpenCV) из нашего `.spec`, а также строки
   `%define __provides_exclude_from` / `%define __requires_exclude`.


## Ключевые фрагменты (если правите вручную)

### .pro — блок OpenCV
```pro
OPENCV_SOURCE_PATH = $$PWD/opencv/opencv
OPENCV_BUILD_PATH  = $$OUT_PWD/opencv

opencv_library_install.files = $$OPENCV_BUILD_PATH/lib/*.so*
opencv_library_install.path = /usr/share/$$TARGET/lib/
opencv_library_install.CONFIG = no_check_exist
INSTALLS += opencv_library_install

INCLUDEPATH += \
    $$OPENCV_BUILD_PATH \
    $$OPENCV_BUILD_PATH/include \
    $$OPENCV_SOURCE_PATH/include \
    $$OPENCV_SOURCE_PATH/modules/core/include \
    $$OPENCV_SOURCE_PATH/modules/imgproc/include \
    $$OPENCV_SOURCE_PATH/modules/imgcodecs/include \
    $$OPENCV_SOURCE_PATH/modules/dnn/include

LIBS += -L$$OPENCV_BUILD_PATH/lib/ \
    -lopencv_dnn -lopencv_imgcodecs -lopencv_imgproc -lopencv_core

QMAKE_RPATHDIR += /usr/share/$$TARGET/lib
```

### .spec — сборка OpenCV (ключевые флаги под dnn)
```spec
-DBUILD_LIST=core,imgproc,imgcodecs,dnn
-DWITH_PROTOBUF=ON
-DBUILD_PROTOBUF=ON
-DOPENCV_DNN_OPENCL=OFF
```
Полную секцию `%build` смотрите в `rpm/ru.petrsu.auroraedge.spec`.


## Возможные проблемы

- **Путь к исходникам OpenCV в .spec.** `-H/-S` указывают на
  `%{_builddir}/%{name}-%{version}/opencv/opencv`. Если сборка не находит
  `CMakeLists.txt` OpenCV — проверьте фактический путь в распакованном тарболе
  и поправьте.
- **libprotobuf.so в lib/.** Если `BUILD_PROTOBUF=ON` создаёт `libprotobuf.so*` —
  он уже включён в `__requires_exclude`; убедитесь, что строка на месте.
- **Версия OpenCV** — только 4.x (в 3.x ONNX-импортёр беднее).
- **Сборка не запускает компиляцию OpenCV.** OpenCV строится в секции `%build`
  RPM-спеки → собирайте именно как RPM (Build/Deploy в IDE), а не «голым» make.
- **Долго/не собирается** → «Вариант А» (README.md): «Аврора»-клиент к хост-edge,
  OpenCV на устройстве не нужен.
