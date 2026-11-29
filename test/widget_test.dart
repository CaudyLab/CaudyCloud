import 'package:flutter_test/flutter_test.dart';

import 'package:caudyclood_mobile/models/upload_item.dart';

void main() {
  test('Les statuts d\'envoi sont sérialisables', () {
    final item = UploadItem(
      mediumId: 'medium-1',
      filename: 'IMG_0001.jpg',
      filePath: '/tmp/IMG_0001.jpg',
      size: 1234,
    );
    final map = item.toMap();
    final restored = UploadItem.fromMap(map);

    expect(restored.mediumId, 'medium-1');
    expect(restored.filename, 'IMG_0001.jpg');
    expect(restored.status, UploadStatus.queued);
    expect(restored.size, 1234);
  });
}
