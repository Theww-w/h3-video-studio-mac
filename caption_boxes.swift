import Foundation
import Vision
let request = VNRecognizeTextRequest()
request.recognitionLanguages = ["zh-Hans", "en-US"]
request.recognitionLevel = .accurate
request.usesLanguageCorrection = false
try VNImageRequestHandler(url: URL(fileURLWithPath: CommandLine.arguments[1])).perform([request])
let boxes = (request.results ?? []).filter { $0.confidence >= 0.2 }.map { observation in
    let b = observation.boundingBox
    return [Double(b.minX), Double(1-b.maxY), Double(b.maxX), Double(1-b.minY)]
}
let data = try JSONSerialization.data(withJSONObject: boxes)
print(String(data: data, encoding: .utf8)!)
