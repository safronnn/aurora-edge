# RPM-спецификация «Aurora Edge» (локальный инференс YOLOv8n).
# Сборка: qmake-приложение + OpenCV (core,imgproc,imgcodecs,dnn) ИЗ ИСХОДНИКОВ,
# т.к. пакета OpenCV в репозитории Авроры нет. См. OPENCV_DNN.md.

Name:       ru.petrsu.auroraedge
Summary:    Aurora Edge — локальная детекция объектов (YOLOv8n, edge computing)
Version:    0.1.0
Release:    1
License:    MIT
URL:        https://developer.auroraos.ru/
Source0:    %{name}-%{version}.tar.bz2

Requires:   sailfishsilica-qt5 >= 0.10.9

BuildRequires:  pkgconfig(Qt5Core)
BuildRequires:  pkgconfig(Qt5Quick)
BuildRequires:  pkgconfig(Qt5Gui)
BuildRequires:  pkgconfig(Qt5Qml)
BuildRequires:  pkgconfig(auroraapp)
BuildRequires:  cmake
BuildRequires:  desktop-file-utils

%description
Демонстрационное приложение к магистерской диссертации: периферийная обработка
видеоданных непосредственно на устройстве с ОС «Аврора». Модель YOLOv8n (ONNX)
исполняется локально через OpenCV DNN; в сеть передаётся только результат
детекции, а не исходный кадр.

# .so из bundled OpenCV не должны порождать авто-provides/requires пакета.
%define __provides_exclude_from ^%{_datadir}/%{name}/lib/.*$
%define __requires_exclude ^(libjpeg.*|libtiff.*|libwebp.*|libpng.*|libopenjp2.*|libstdc\+\+.*|libprotobuf.*|libopencv_core.*|libopencv_imgproc.*|libopencv_imgcodecs.*|libopencv_dnn.*)$

%prep
%setup -q -n %{name}-%{version}

%build
# --- 1) Сборка OpenCV из исходников (модули для YOLO: core, imgproc, imgcodecs, dnn) ---
# Путь к исходникам OpenCV ищем динамически: при сборке через sfdk (in-place) рабочая
# папка — корень проекта (opencv/opencv), при сборке из тарбола — подпапка версии.
OPENCV_SRC=$(dirname "$(find "$PWD" -maxdepth 6 -path '*opencv/opencv/CMakeLists.txt' 2>/dev/null | head -n1)")
test -n "$OPENCV_SRC" || { echo "ОШИБКА: исходники OpenCV не найдены под $PWD"; exit 1; }
echo "OpenCV sources: $OPENCV_SRC"
PROJ_DIR="$PWD"
# Убираем артефакты прошлой конфигурации OpenCV ТОЛЬКО если он ещё не собран
# (иначе устаревший Makefile тянет отключённые 3rdparty: jasper/ittnotify/cpufeatures).
# Если libopencv_dnn.so уже есть — переиспользуем готовую сборку (инкрементально).
if [ -d "$RPM_BUILD_DIR/opencv" ] && [ ! -f "$RPM_BUILD_DIR/opencv/lib/libopencv_dnn.so" ]; then
    find "$RPM_BUILD_DIR/opencv" -mindepth 1 -maxdepth 1 ! -name opencv -exec rm -rf {} + 2>/dev/null || true
fi
mkdir -p $RPM_BUILD_DIR/opencv
%cmake -B$RPM_BUILD_DIR/opencv \
    -H"$OPENCV_SRC" \
    -S"$OPENCV_SRC" \
    -DCMAKE_SYSTEM_PROCESSOR=%{_arch} \
    -DCMAKE_CXX_COMPILER=/usr/bin/g++ \
    -DCMAKE_MAKE_PROGRAM=/usr/bin/make \
    -DBUILD_TESTS=OFF \
    -DBUILD_PERF_TESTS=OFF \
    -DBUILD_EXAMPLES=OFF \
    -DBUILD_LIST=core,imgproc,imgcodecs,dnn \
    -DWITH_PROTOBUF=ON \
    -DBUILD_PROTOBUF=ON \
    -DWITH_JPEG=ON \
    -DWITH_PNG=ON \
    -DWITH_TIFF=OFF \
    -DWITH_WEBP=OFF \
    -DWITH_JASPER=OFF \
    -DWITH_OPENJPEG=OFF \
    -DWITH_OPENEXR=OFF \
    -DWITH_ITT=OFF \
    -DWITH_IPP=OFF \
    -DWITH_QUIRC=OFF \
    -DWITH_ADE=OFF \
    -DBUILD_ITT=OFF \
    -DBUILD_JASPER=OFF \
    -DBUILD_WEBP=OFF \
    -DBUILD_TIFF=OFF \
    -DBUILD_OPENJPEG=OFF \
    -DBUILD_OPENEXR=OFF \
    -DOPENCV_DNN_OPENCL=OFF \
    -DWITH_EIGEN=ON \
    -DWITH_VULKAN=OFF \
    -DWITH_V4L=OFF \
    -DWITH_FFMPEG=OFF \
    -DWITH_GSTREAMER=OFF \
    -DWITH_MSMF=OFF \
    -DWITH_DSHOW=OFF \
    -DWITH_AVFOUNDATION=OFF \
    -DVIDEOIO_ENABLE_PLUGINS=OFF \
    -DHIGHGUI_ENABLE_PLUGINS=OFF \
    -DBUILD_JAVA=OFF \
    -DBUILD_FAT_JAVA_LIB=OFF \
    -DBUILD_opencv_python2=OFF \
    -DBUILD_opencv_python3=OFF \
    -DENABLE_PYLINT=OFF \
    -DENABLE_FLAKE8=OFF \
    -DWITH_CAROTENE=OFF;
cd $RPM_BUILD_DIR/opencv
cmake --build . -j4
cd "$PROJ_DIR"

# --- 2) Сборка приложения (qmake), линкуется со свежесобранным OpenCV ---
%qmake5
%make_build

%install
rm -rf %{buildroot}
%make_install

desktop-file-install --delete-original \
  --dir %{buildroot}%{_datadir}/applications \
  %{buildroot}%{_datadir}/applications/*.desktop

%files
%defattr(-,root,root,-)
%{_bindir}/%{name}
%{_datadir}/%{name}
%{_datadir}/applications/%{name}.desktop
%{_datadir}/icons/hicolor/*/apps/%{name}.png

%changelog
* Mon Jun 01 2026 Сафронов Ф.М. <author@example.org> 0.1.0-1
- Локальный инференс YOLOv8n на ОС «Аврора»; OpenCV (с dnn) собирается из исходников.
