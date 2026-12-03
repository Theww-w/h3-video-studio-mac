import Foundation
import Speech
guard let recognizer = SFSpeechRecognizer(locale:Locale(identifier:"zh-CN")),
      recognizer.supportsOnDeviceRecognition else { exit(2) }
let request=SFSpeechURLRecognitionRequest(url:URL(fileURLWithPath:CommandLine.arguments[1]))
request.requiresOnDeviceRecognition=true
request.shouldReportPartialResults=false
let task=recognizer.recognitionTask(with:request) { result,error in
    if let result=result, result.isFinal {
        let rows=result.bestTranscription.segments.map { ["second":$0.timestamp,"duration":$0.duration,"text":$0.substring] as [String:Any] }
        if let data=try? JSONSerialization.data(withJSONObject:rows) { print(String(data:data,encoding:.utf8)!) }
        exit(0)
    }
    if error != nil { exit(2) }
}
RunLoop.main.run(until:Date(timeIntervalSinceNow:40))
exit(2)
