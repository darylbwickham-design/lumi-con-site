const fieldOfView = 32
const padding = 1.15

export function fitComparisonCamera({ phase, height, aspect, yaw, pitch, zoom, panX, panY }) {
  const sinYaw = Math.sin(yaw)
  const cosYaw = Math.cos(yaw)
  const sinPitch = Math.sin(pitch)
  const cosPitch = Math.cos(pitch)
  const right = [cosYaw, 0, -sinYaw]
  const up = [-sinYaw * sinPitch, cosPitch, -cosYaw * sinPitch]
  const back = [sinYaw * cosPitch, sinPitch, cosYaw * cosPitch]
  const tanHalfFov = Math.tan(fieldOfView * Math.PI / 360)

  // Include the platform, its supports, and the tower in world units.
  // Fit every pane against the same envelope so the visible scale stays equal.
  const platformRadius = phase >= 6 ? 65 : 53
  const crownRadius = phase >= 6 ? 24 : 13
  const points = []
  for (let i = 0; i < 32; i++) {
    const angle = 2 * Math.PI * i / 32
    const x = Math.cos(angle)
    const z = Math.sin(angle)
    points.push(
      [platformRadius * x, -4, platformRadius * z],
      [platformRadius * x, 9, platformRadius * z],
      [crownRadius * x, height + 4, crownRadius * z]
    )
  }
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
  const projectedY = points.map(point => dot(point, up))
  const centerY = (Math.min(...projectedY) + Math.max(...projectedY)) / 2
  let distance = 0
  for (const point of points) {
    const vertical = Math.abs(dot(point, up) - centerY)
    const horizontal = Math.abs(dot(point, right)) / aspect
    const requiredDistance = dot(point, back) + padding * Math.max(vertical, horizontal) / tanHalfFov
    distance = Math.max(distance, requiredDistance)
  }
  distance *= zoom
  const span = 2 * distance * tanHalfFov
  const target = up.map((axis, i) => axis * (centerY + panY * span) + right[i] * panX * span)
  const position = target.map((axis, i) => axis + back[i] * distance)

  return { position, target, aspect, fov: fieldOfView, near: Math.max(.02, distance * .002), far: distance + 1200, span }
}
