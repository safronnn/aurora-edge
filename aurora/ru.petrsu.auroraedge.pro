# qmake-проект приложения «Aurora Edge» (локальный инференс YOLOv8n на устройстве).
# OpenCV собирается из исходников (см. OPENCV_DNN.md) — пакета OpenCV в репозитории
# Авроры нет. Блоки OpenCV помечены маркером [OPENCV].
#
# Если проект создан из шаблона Aurora IDE — достаточно перенести сюда блоки [OPENCV]
# и наши src/ + qml/. Развёртывание desktop/icons/qml ниже дано явно.

TARGET = ru.petrsu.auroraedge

CONFIG += auroraapp c++14
QT += quick gui qml network

SOURCES += \
    src/main.cpp \
    src/bench_runner.cpp \
    src/linkprofile.cpp \
    src/detector.cpp \
    src/framereceiver.cpp \
    src/resultsender.cpp \
    src/streampipeline.cpp

HEADERS += \
    src/bench_runner.h \
    src/linkprofile.h \
    src/detector.h \
    src/framereceiver.h \
    src/resultsender.h \
    src/streampipeline.h

DISTFILES += \
    qml/ru.petrsu.auroraedge.qml \
    qml/pages/StreamPage.qml \
    qml/components/DebugConsole.qml \
    qml/cover/CoverPage.qml \
    rpm/ru.petrsu.auroraedge.spec \
    ru.petrsu.auroraedge.desktop \
    OPENCV_DNN.md

# --- развёртывание QML ---
qml_files.files = qml
qml_files.path = /usr/share/$$TARGET
INSTALLS += qml_files

# --- ярлык приложения ---
desktop.files = ru.petrsu.auroraedge.desktop
desktop.path = /usr/share/applications
INSTALLS += desktop

# --- иконки приложения (раскладка как в шаблоне Aurora: icons/<размер>/<name>.png) ---
icon86.files = icons/86x86/ru.petrsu.auroraedge.png
icon86.path = /usr/share/icons/hicolor/86x86/apps
INSTALLS += icon86

icon108.files = icons/108x108/ru.petrsu.auroraedge.png
icon108.path = /usr/share/icons/hicolor/108x108/apps
INSTALLS += icon108

icon128.files = icons/128x128/ru.petrsu.auroraedge.png
icon128.path = /usr/share/icons/hicolor/128x128/apps
INSTALLS += icon128

icon172.files = icons/172x172/ru.petrsu.auroraedge.png
icon172.path = /usr/share/icons/hicolor/172x172/apps
INSTALLS += icon172

# --- модель и тестовый кадр ---
model.files = models/yolov8n.onnx
model.path = /usr/share/$$TARGET/models
model.CONFIG = no_check_exist
INSTALLS += model

image.files = images/test.jpg
image.path = /usr/share/$$TARGET/images
image.CONFIG = no_check_exist
INSTALLS += image

# ============================ [OPENCV] начало ============================
# Исходники OpenCV распаковать в: <корень проекта>/opencv/opencv/
# Сама сборка OpenCV запускается из rpm/<name>.spec (%build), здесь — только
# пути к заголовкам и библиотекам, которые там создаются.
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

# порядок важен при статической линковке зависимостей: dnn -> imgcodecs -> imgproc -> core
LIBS += -L$$OPENCV_BUILD_PATH/lib/ \
    -lopencv_dnn -lopencv_imgcodecs -lopencv_imgproc -lopencv_core

# чтобы приложение нашло bundled .so в рантайме
QMAKE_RPATHDIR += /usr/share/$$TARGET/lib
# ============================ [OPENCV] конец =============================
