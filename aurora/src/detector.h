#ifndef DETECTOR_H
#define DETECTOR_H

#include <QObject>
#include <QString>
#include <QVariantList>
#include <opencv2/core.hpp>
#include <opencv2/dnn.hpp>

// Порт логики edge/yolo_onnx.py на C++ для ОС «Аврора».
// Инференс YOLOv8n (ONNX) через OpenCV DNN выполняется ЛОКАЛЬНО на устройстве:
// это и есть edge computing «на самом устройстве» — в сеть уходит только результат.
class Detector : public QObject
{
    Q_OBJECT
    Q_PROPERTY(double inferMs READ inferMs NOTIFY inferMsChanged)
    Q_PROPERTY(QString modelPath READ modelPath WRITE setModelPath NOTIFY modelPathChanged)
    Q_PROPERTY(bool ready READ ready NOTIFY readyChanged)
    Q_PROPERTY(double confThreshold READ confThreshold WRITE setConfThreshold NOTIFY confThresholdChanged)
    Q_PROPERTY(double iouThreshold READ iouThreshold WRITE setIouThreshold NOTIFY iouThresholdChanged)

public:
    explicit Detector(QObject *parent = nullptr);

    double inferMs() const { return m_inferMs; }
    QString modelPath() const { return m_modelPath; }
    bool ready() const { return m_ready; }
    double confThreshold() const { return m_confThreshold; }
    double iouThreshold() const { return m_iouThreshold; }

    void setModelPath(const QString &path);
    void setConfThreshold(double v);
    void setIouThreshold(double v);

    // Загрузка модели по текущему modelPath. Возвращает true при успехе.
    Q_INVOKABLE bool loadModel();

    // Инференс одного файла-изображения (jpg/png).
    // Возвращает список детекций: { class_id, class_name, confidence, x, y, x2, y2 }
    // в координатах исходного изображения. Заодно отдаёт imageWidth/imageHeight.
    Q_INVOKABLE QVariantList detectFile(const QString &imagePath);

    // Инференс закодированного JPEG-буфера (например, принятого по сети).
    Q_INVOKABLE QVariantList detectJpeg(const QByteArray &jpeg);

signals:
    void inferMsChanged();
    void modelPathChanged();
    void readyChanged();
    void confThresholdChanged();
    void iouThresholdChanged();
    void error(const QString &message);

private:
    QVariantList detectMat(const cv::Mat &bgr);
    static QString classNameFor(int classId);

    cv::dnn::Net m_net;
    QString m_modelPath;
    double m_inferMs = 0.0;
    double m_confThreshold = 0.25;
    double m_iouThreshold = 0.45;
    bool m_ready = false;
};

#endif // DETECTOR_H
