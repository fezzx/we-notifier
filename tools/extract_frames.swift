import Foundation
import AppKit
import AVFoundation

// 用法: extract_frames <video> <outdir> [width height fps]
// 默认 960x540 @ 20fps；传入 1280 720 20 可按原分辨率抽帧。
let args = CommandLine.arguments
guard args.count >= 3 else {
    print("usage: extract_frames <video> <outdir> [width height fps]")
    exit(2)
}
let video = args[1]
let outDir = args[2]
let W = args.count > 3 ? Int(args[3]) ?? 960 : 960
let H = args.count > 4 ? Int(args[4]) ?? 540 : 540
let fps = args.count > 5 ? Double(args[5]) ?? 20.0 : 20.0

let asset = AVAsset(url: URL(fileURLWithPath: video))
let dur = CMTimeGetSeconds(asset.duration)
// 末尾留一帧余量，避免解码器在片尾返回 -11832 "Cannot Open"
let count = max(1, Int(dur * fps) - 1)
let gen = AVAssetImageGenerator(asset: asset)
gen.appliesPreferredTrackTransform = true
let tol = CMTime(seconds: 0.5 / fps, preferredTimescale: 600)
gen.requestedTimeToleranceAfter = tol
gen.requestedTimeToleranceBefore = tol
let cs = CGColorSpaceCreateDeviceRGB()

for i in 0..<count {
    let t = (Double(i) + 0.5) / fps
    let cm = CMTime(seconds: t, preferredTimescale: 600)
    autoreleasepool {
        do {
            let cg = try gen.copyCGImage(at: cm, actualTime: nil)
            guard let ctx = CGContext(data: nil, width: W, height: H,
                                      bitsPerComponent: 8, bytesPerRow: 0,
                                      space: cs,
                                      bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
            else { return }
            ctx.interpolationQuality = .high
            ctx.draw(cg, in: CGRect(x: 0, y: 0, width: W, height: H))
            guard let out = ctx.makeImage() else { return }
            let rep = NSBitmapImageRep(cgImage: out)
            if let data = rep.representation(using: .png, properties: [:]) {
                try data.write(to: URL(fileURLWithPath: String(format: "%@/f%03d.png", outDir, i)))
            }
        } catch {
            print("frame \(i) failed: \(error)")
        }
    }
    if i % 40 == 0 { print("progress \(i)/\(count)") }
}
print("done: \(count) frames, duration \(dur)s, size \(W)x\(H)")
