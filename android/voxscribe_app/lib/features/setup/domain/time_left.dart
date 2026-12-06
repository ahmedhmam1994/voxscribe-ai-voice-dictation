/// "about 12 minutes left" for a download, so a slow line reads as a wait
/// and not as a stuck app. Empty while the time left is not known yet.
String timeLeftLabel(int? seconds) {
  if (seconds == null) return '';
  if (seconds < 60) return 'less than a minute left';
  if (seconds < 90) return 'about 1 minute left';
  final minutes = (seconds / 60).round();
  if (minutes < 90) return 'about $minutes minutes left';
  final hours = (seconds / 3600).round();
  return hours == 1 ? 'about 1 hour left' : 'about $hours hours left';
}

/// [timeLeftLabel] with a leading ", " to follow a percentage, or nothing.
String timeLeftSuffix(int? seconds) {
  final label = timeLeftLabel(seconds);
  return label.isEmpty ? '' : ', $label';
}
