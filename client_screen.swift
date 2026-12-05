import Foundation
import Vision
import AppKit
import CoreGraphics
let windows = CGWindowListCopyWindowInfo(.optionOnScreenOnly, kCGNullWindowID) as? [[String:Any]] ?? []
guard CommandLine.arguments.count>1, let image=NSImage(contentsOfFile:CommandLine.arguments[1])?.cgImage(forProposedRect:nil,context:nil,hints:nil) else {exit(1)}
let request=VNRecognizeTextRequest();request.recognitionLevel = .accurate;request.recognitionLanguages=["zh-Hans","en-US"]
try VNImageRequestHandler(cgImage:image).perform([request])
let rows=(request.results ?? []).compactMap { item -> [String:Any]? in guard let text=item.topCandidates(1).first?.string else{return nil};let b=item.boundingBox;return ["text":text,"x":b.midX,"y":1-b.midY,"width":b.width,"height":b.height] }
let result:[String:Any] = ["text":rows]
let data=try JSONSerialization.data(withJSONObject:result,options:[.sortedKeys]);print(String(data:data,encoding:.utf8)!)
