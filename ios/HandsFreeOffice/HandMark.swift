import CoreGraphics

/// Original waving-hand outline in a 48 × 48 view box.
enum HandMark {
    static var path: CGPath {
        let hand = CGMutablePath()
        func move(_ x: CGFloat, _ y: CGFloat) { hand.move(to: CGPoint(x: x, y: y)) }
        func line(_ x: CGFloat, _ y: CGFloat) { hand.addLine(to: CGPoint(x: x, y: y)) }
        func arc(_ x: CGFloat, _ y: CGFloat, _ u: CGFloat, _ v: CGFloat) {
            hand.addQuadCurve(to: CGPoint(x: x, y: y), control: CGPoint(x: u, y: v))
        }
        move(14, 26)
        line(9, 17)
        arc(14, 14, 7, 10)
        line(19, 22)
        line(12, 9)
        arc(17, 6, 10, 3)
        line(24, 19)
        line(19, 7)
        arc(24, 5, 18, 1)
        line(30, 18)
        line(27, 10)
        arc(32, 8, 26, 4)
        line(36, 18)
        arc(38, 29, 39, 24)
        arc(20, 42, 36, 44)
        arc(10, 35, 15, 41)
        line(3, 26)
        arc(7, 22, 1, 20)
        line(14, 28)
        arc(20, 34, 15, 32)
        move(38, 4)
        arc(45, 15, 44, 8)
        move(40, 10)
        arc(41.5, 14, 41, 11.5)
        move(3, 35)
        arc(12, 44, 6, 41)
        return hand
    }
}
