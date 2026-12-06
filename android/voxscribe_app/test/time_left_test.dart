import 'package:flutter_test/flutter_test.dart';
import 'package:voxscribe_app/features/setup/domain/time_left.dart';

void main() {
  test('says nothing until the speed is known', () {
    expect(timeLeftLabel(null), '');
    expect(timeLeftSuffix(null), '');
  });

  test('rounds to words a person reads at a glance', () {
    expect(timeLeftLabel(20), 'less than a minute left');
    expect(timeLeftLabel(75), 'about 1 minute left');
    expect(timeLeftLabel(12 * 60 + 20), 'about 12 minutes left');
    expect(timeLeftLabel(89 * 60), 'about 89 minutes left');
    expect(timeLeftLabel(95 * 60), 'about 2 hours left');
    expect(timeLeftSuffix(700), ', about 12 minutes left');
  });
}
