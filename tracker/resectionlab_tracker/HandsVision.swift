// Apple Vision fallback. The capture process sends length-prefixed JPEG frames.
// No camera access, files or model downloads in this worker.
import Foundation
import Vision

struct Hand: Encodable {
    let slot: String
    let confidence: Float
    let landmarks: [[Double]]
}

let joints: [VNHumanHandPoseObservation.JointName] = [
    .wrist, .thumbCMC, .thumbMP, .thumbIP, .thumbTip,
    .indexMCP, .indexPIP, .indexDIP, .indexTip,
    .middleMCP, .middlePIP, .middleDIP, .middleTip,
    .ringMCP, .ringPIP, .ringDIP, .ringTip,
    .littleMCP, .littlePIP, .littleDIP, .littleTip
]

func readExactly(_ count: Int) throws -> Data? {
    var data = Data()
    while data.count < count {
        guard let chunk = try FileHandle.standardInput.read(upToCount: count - data.count),
              !chunk.isEmpty else { return nil }
        data.append(chunk)
    }
    return data
}

let request = VNDetectHumanHandPoseRequest()
request.maximumHandCount = 2
while let header = try readExactly(4) {
    let count = header.reduce(0) { 256 * $0 + Int($1) }
    guard count > 0, count <= 32_000_000, let data = try readExactly(count) else { break }
    try autoreleasepool {
        try VNImageRequestHandler(data: data).perform([request])
        var hands = [Hand]()
        for observation in request.results ?? [] {
            let slot: String
            switch observation.chirality {
            case .left: slot = "left"
            case .right: slot = "right"
            default: continue
            }
            let points = joints.compactMap { try? observation.recognizedPoint($0) }
            guard points.count == joints.count, points.allSatisfy({ $0.confidence > 0 }) else { continue }
            let confidence = points.map(\.confidence).reduce(0, +) / Float(points.count)
            let coords = points.map { [Double($0.location.x), 1 - Double($0.location.y), 0.0] }
            hands.append(Hand(slot: slot, confidence: confidence, landmarks: coords))
        }
        var line = try JSONEncoder().encode(hands)
        line.append(10)
        FileHandle.standardOutput.write(line)
    }
}
