#include "detector.h"

#include <QElapsedTimer>
#include <QFileInfo>
#include <algorithm>
#include <vector>

#include <opencv2/imgcodecs.hpp>
#include <opencv2/imgproc.hpp>

// 80 классов COCO — соответствуют COCO_CLASS_NAMES из edge/yolo_onnx.py.
static const char *const kCocoNames[] = {
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck",
    "boat", "traffic light", "fire hydrant", "stop sign", "parking meter", "bench",
    "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra",
    "giraffe", "backpack", "umbrella", "handbag", "tie", "suitcase", "frisbee",
    "skis", "snowboard", "sports ball", "kite", "baseball bat", "baseball glove",
    "skateboard", "surfboard", "tennis racket", "bottle", "wine glass", "cup",
    "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange",
    "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch",
    "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse",
    "remote", "keyboard", "cell phone", "microwave", "oven", "toaster", "sink",
    "refrigerator", "book", "clock", "vase", "scissors", "teddy bear", "hair drier",
    "toothbrush"
};
static const int kCocoCount = static_cast<int>(sizeof(kCocoNames) / sizeof(kCocoNames[0]));

Detector::Detector(QObject *parent)
    : QObject(parent)
    , m_modelPath(QStringLiteral("/usr/share/ru.petrsu.auroraedge/models/yolov8n.onnx"))
{
}

QString Detector::classNameFor(int classId)
{
    if (classId >= 0 && classId < kCocoCount) {
        return QString::fromLatin1(kCocoNames[classId]);
    }
    return QString::number(classId);
}

void Detector::setModelPath(const QString &path)
{
    if (path == m_modelPath) {
        return;
    }
    m_modelPath = path;
    emit modelPathChanged();
    if (m_ready) {
        m_ready = false;
        emit readyChanged();
    }
}

void Detector::setConfThreshold(double v)
{
    if (qFuzzyCompare(v, m_confThreshold)) {
        return;
    }
    m_confThreshold = v;
    emit confThresholdChanged();
}

void Detector::setIouThreshold(double v)
{
    if (qFuzzyCompare(v, m_iouThreshold)) {
        return;
    }
    m_iouThreshold = v;
    emit iouThresholdChanged();
}

bool Detector::loadModel()
{
    QFileInfo fi(m_modelPath);
    if (!fi.isFile()) {
        emit error(QStringLiteral("Файл модели не найден: %1").arg(m_modelPath));
        return false;
    }
    try {
        m_net = cv::dnn::readNetFromONNX(m_modelPath.toStdString());
        // На устройстве доступен только CPU-бэкенд.
        m_net.setPreferableBackend(cv::dnn::DNN_BACKEND_OPENCV);
        m_net.setPreferableTarget(cv::dnn::DNN_TARGET_CPU);
    } catch (const cv::Exception &e) {
        emit error(QStringLiteral("Не удалось загрузить ONNX: %1").arg(QString::fromStdString(e.what())));
        return false;
    }
    m_ready = true;
    emit readyChanged();
    return true;
}

QVariantList Detector::detectFile(const QString &imagePath)
{
    cv::Mat bgr = cv::imread(imagePath.toStdString(), cv::IMREAD_COLOR);
    if (bgr.empty()) {
        emit error(QStringLiteral("Не удалось прочитать изображение: %1").arg(imagePath));
        return {};
    }
    return detectMat(bgr);
}

QVariantList Detector::detectJpeg(const QByteArray &jpeg)
{
    std::vector<uchar> buf(jpeg.begin(), jpeg.end());
    cv::Mat bgr = cv::imdecode(buf, cv::IMREAD_COLOR);
    if (bgr.empty()) {
        emit error(QStringLiteral("Не удалось декодировать JPEG-буфер"));
        return {};
    }
    return detectMat(bgr);
}

// Препроцесс, прямой проход и NMS — построчно повторяют infer_bgr() из yolo_onnx.py.
QVariantList Detector::detectMat(const cv::Mat &bgr)
{
    QVariantList result;
    if (!m_ready) {
        if (!loadModel()) {
            return result;
        }
    }

    const int height = bgr.rows;
    const int width = bgr.cols;
    const int length = std::max(height, width);

    // Квадратный холст со вставкой кадра в левый верхний угол (letterbox без искажений).
    cv::Mat square = cv::Mat::zeros(length, length, CV_8UC3);
    bgr.copyTo(square(cv::Rect(0, 0, width, height)));
    const double scale = static_cast<double>(length) / 640.0;

    QElapsedTimer timer;
    timer.start();

    cv::Mat blob = cv::dnn::blobFromImage(
        square, 1.0 / 255.0, cv::Size(640, 640), cv::Scalar(), /*swapRB=*/true, /*crop=*/false);
    m_net.setInput(blob);

    cv::Mat output;
    try {
        output = m_net.forward();
    } catch (const cv::Exception &e) {
        emit error(QStringLiteral("Ошибка инференса: %1").arg(QString::fromStdString(e.what())));
        return result;
    }

    // YOLOv8 ONNX выдаёт тензор [1, 84, 8400]: 4 координаты + 80 классов на 8400 кандидатов.
    const int dims = output.size[1];      // 84
    const int numBoxes = output.size[2];   // 8400
    cv::Mat raw(dims, numBoxes, CV_32F, output.ptr<float>(0));
    cv::Mat det;
    cv::transpose(raw, det);               // [8400, 84]

    std::vector<cv::Rect> boxes;
    std::vector<float> scores;
    std::vector<int> classIds;
    boxes.reserve(64);
    scores.reserve(64);
    classIds.reserve(64);

    const int numClasses = dims - 4;
    for (int i = 0; i < det.rows; ++i) {
        const float *row = det.ptr<float>(i);
        const float cx = row[0];
        const float cy = row[1];
        const float w = row[2];
        const float h = row[3];

        cv::Mat classScores(1, numClasses, CV_32F, const_cast<float *>(row + 4));
        cv::Point maxLoc;
        double maxScore = 0.0;
        cv::minMaxLoc(classScores, nullptr, &maxScore, nullptr, &maxLoc);

        if (maxScore >= m_confThreshold) {
            const int left = static_cast<int>(cx - 0.5f * w);
            const int top = static_cast<int>(cy - 0.5f * h);
            boxes.emplace_back(left, top, static_cast<int>(w), static_cast<int>(h));
            scores.push_back(static_cast<float>(maxScore));
            classIds.push_back(maxLoc.x);
        }
    }

    m_inferMs = static_cast<double>(timer.nsecsElapsed()) / 1e6;
    emit inferMsChanged();

    if (boxes.empty()) {
        return result;
    }

    std::vector<int> keep;
    cv::dnn::NMSBoxes(boxes, scores, static_cast<float>(m_confThreshold),
                      static_cast<float>(m_iouThreshold), keep);

    for (int idx : keep) {
        const cv::Rect &b = boxes[idx];
        int x1 = static_cast<int>(std::lround(b.x * scale));
        int y1 = static_cast<int>(std::lround(b.y * scale));
        int x2 = static_cast<int>(std::lround((b.x + b.width) * scale));
        int y2 = static_cast<int>(std::lround((b.y + b.height) * scale));

        x1 = std::max(0, std::min(x1, width - 1));
        y1 = std::max(0, std::min(y1, height - 1));
        x2 = std::max(0, std::min(x2, width - 1));
        y2 = std::max(0, std::min(y2, height - 1));

        const int classId = classIds[idx];
        QVariantMap d;
        d.insert(QStringLiteral("class_id"), classId);
        d.insert(QStringLiteral("class_name"), classNameFor(classId));
        d.insert(QStringLiteral("confidence"), static_cast<double>(scores[idx]));
        d.insert(QStringLiteral("x"), x1);
        d.insert(QStringLiteral("y"), y1);
        d.insert(QStringLiteral("x2"), x2);
        d.insert(QStringLiteral("y2"), y2);
        d.insert(QStringLiteral("imageWidth"), width);
        d.insert(QStringLiteral("imageHeight"), height);
        result.append(d);
    }

    return result;
}
