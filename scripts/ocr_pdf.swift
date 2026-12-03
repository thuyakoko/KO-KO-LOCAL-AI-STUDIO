import Foundation
import PDFKit
import Vision
import AppKit

// Read-only PDF OCR. One document per worker avoids concurrent PDFKit access.
let path = CommandLine.arguments[1]
let output = CommandLine.arguments[2]
guard let initial = PDFDocument(url: URL(fileURLWithPath: path)) else { fatalError("Cannot open PDF") }
let count = initial.pageCount
let lock = NSLock()
var results = [[String: Any]]()
DispatchQueue.concurrentPerform(iterations: 4) { worker in
    guard let document = PDFDocument(url: URL(fileURLWithPath: path)) else { return }
    for index in stride(from: worker, to: count, by: 4) {
        autoreleasepool {
            guard let page = document.page(at: index) else { return }
            let bounds = page.bounds(for: .mediaBox)
            let scale: CGFloat = 2
            guard let ctx = CGContext(data: nil, width: Int(bounds.width * scale), height: Int(bounds.height * scale), bitsPerComponent: 8, bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return }
            ctx.setFillColor(NSColor.white.cgColor)
            ctx.fill(CGRect(x: 0, y: 0, width: CGFloat(ctx.width), height: CGFloat(ctx.height)))
            ctx.scaleBy(x: scale, y: scale)
            ctx.translateBy(x: -bounds.minX, y: -bounds.minY)
            page.draw(with: .mediaBox, to: ctx)
            guard let image = ctx.makeImage() else { return }
            let request = VNRecognizeTextRequest()
            request.recognitionLevel = .accurate
            request.recognitionLanguages = ["en-US"]
            request.usesLanguageCorrection = true
            do {
                try VNImageRequestHandler(cgImage: image).perform([request])
                let text = (request.results ?? []).compactMap { $0.topCandidates(1).first?.string }.joined(separator: "\n")
                lock.lock()
                results.append(["page": index + 1, "text": text])
                if results.count % 25 == 0 { fputs("OCR \(results.count)/\(count)\n", stderr) }
                lock.unlock()
            } catch { fputs("Page \(index + 1): \(error)\n", stderr) }
        }
    }
}
results.sort { ($0["page"] as! Int) < ($1["page"] as! Int) }
try JSONSerialization.data(withJSONObject: results).write(to: URL(fileURLWithPath: output))
print("Saved \(results.count)/\(count) pages to \(output)")
