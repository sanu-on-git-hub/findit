import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:tracker/app.dart';

void main() {
  testWidgets('Findit home screen renders destination prompt', (tester) async {
    await tester.pumpWidget(const ProviderScope(child: TrackerApp()));
    expect(find.text('Findit'), findsOneWidget);
    expect(find.text('To: Where do you want to go?'), findsOneWidget);
  });
}
