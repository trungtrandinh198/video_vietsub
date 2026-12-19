import CoreGraphics
import Foundation
import Vision

struct Box: Encodable {
    let text: String
    let x, y, width, height: Double
}

enum ScanError: Error { case invalidFrame, missingChinese }

let input = FileHandle.standardInput

func readLineBytes() throws -> String? {
    var data = Data()
    while let byte = try input.read(upToCount: 1), !byte.isEmpty {
        if byte.first == 10 { return String(decoding: data, as: UTF8.self) }
        data.append(byte)
        if data.count > 100 { throw ScanError.invalidFrame }
    }
    if !data.isEmpty { throw ScanError.invalidFrame }
    return nil
}

do {
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.revision = VNRecognizeTextRequest.currentRevision
    let supported = try VNRecognizeTextRequest.supportedRecognitionLanguages(for: .accurate, revision: request.revision)
    request.recognitionLanguages = ["zh-Hans", "zh-Hant", "en-US"].filter { supported.contains($0) }
    guard request.recognitionLanguages.contains(where: { $0.hasPrefix("zh") }) else { throw ScanError.missingChinese }
    let encoder = JSONEncoder()

    while let header = try readLineBytes() {
        guard header == "P6", let size = try readLineBytes()?.split(separator: " "),
              size.count == 2, let width = Int(size[0]), let height = Int(size[1]),
              width > 0, height > 0, try readLineBytes() == "255" else { throw ScanError.invalidFrame }
        let length = width * height * 3
        let boxes = try autoreleasepool { () throws -> [Box] in
            var pixels = Data()
            while pixels.count < length {
                guard let chunk = try input.read(upToCount: length - pixels.count), !chunk.isEmpty else {
                    throw ScanError.invalidFrame
                }
                pixels.append(chunk)
            }
            let top = height / 2
            let cropHeight = height - top
            guard let provider = CGDataProvider(data: pixels as CFData),
                  let image = CGImage(width: width, height: height, bitsPerComponent: 8, bitsPerPixel: 24,
                                      bytesPerRow: width * 3, space: CGColorSpaceCreateDeviceRGB(),
                                      bitmapInfo: [], provider: provider, decode: nil,
                                      shouldInterpolate: false, intent: .defaultIntent),
                  let cropped = image.cropping(to: CGRect(x: 0, y: top, width: width, height: cropHeight)) else {
                throw ScanError.invalidFrame
            }
            try VNImageRequestHandler(cgImage: cropped).perform([request])
            return (request.results as? [VNRecognizedTextObservation] ?? []).compactMap { observation -> Box? in
                guard let candidate = observation.topCandidates(1).first, candidate.confidence >= 0.4 else {
                    return nil
                }
                let rect = observation.boundingBox
                let scaleY = Double(cropHeight) / Double(height)
                return Box(text: candidate.string, x: Double(rect.minX), y: 1 - Double(rect.maxY) * scaleY,
                           width: Double(rect.width), height: Double(rect.height) * scaleY)
            }
        }
        FileHandle.standardOutput.write(try encoder.encode(boxes))
        FileHandle.standardOutput.write(Data([10]))
    }
} catch {
    FileHandle.standardError.write(Data("\(error)\n".utf8))
    exit(1)
}
