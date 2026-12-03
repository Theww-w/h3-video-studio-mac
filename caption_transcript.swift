import Foundation
import Vision
var rows = [[String: Any]]()
for (index,path) in CommandLine.arguments.dropFirst().enumerated() {
    let request = VNRecognizeTextRequest()
    request.recognitionLanguages = ["zh-Hans", "en-US"]
    request.recognitionLevel = .accurate
    try VNImageRequestHandler(url: URL(fileURLWithPath:path)).perform([request])
    let text = (request.results ?? []).compactMap { $0.topCandidates(1).first?.string }.joined(separator:" ")
    rows.append(["second":Double(index)/2.0, "text":text])
}
let data = try JSONSerialization.data(withJSONObject:rows)
print(String(data:data,encoding:.utf8)!)
