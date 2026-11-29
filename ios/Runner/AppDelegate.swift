import Flutter
import UIKit
import Photos

@main
@objc class AppDelegate: FlutterAppDelegate, FlutterImplicitEngineDelegate, PHPhotoLibraryChangeObserver {
  private let galleryChannelName = "com.caudylab.caudyclood/gallery_changes"
  private var eventSink: FlutterEventSink?

  override func application(
    _ application: UIApplication,
    didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]?
  ) -> Bool {
    let launched = super.application(application, didFinishLaunchingWithOptions: launchOptions)
    PHPhotoLibrary.shared().register(self)
    if let controller = window?.rootViewController as? FlutterViewController {
      let channel = FlutterEventChannel(name: galleryChannelName, binaryMessenger: controller.binaryMessenger)
      channel.setStreamHandler(self)
    }
    return launched
  }

  func didInitializeImplicitFlutterEngine(_ engineBridge: FlutterImplicitEngineBridge) {
    GeneratedPluginRegistrant.register(with: engineBridge.pluginRegistry)
  }

  func photoLibraryDidChange(_ changeInstance: PHChange) {
    DispatchQueue.main.async {
      self.eventSink?(Int(Date().timeIntervalSince1970 * 1000))
    }
  }

  deinit {
    PHPhotoLibrary.shared().unregisterChangeObserver(self)
  }
}

extension AppDelegate: FlutterStreamHandler {
  func onListen(withArguments arguments: Any?, eventSink events: @escaping FlutterEventSink) -> FlutterError? {
    eventSink = events
    return nil
  }

  func onCancel(withArguments arguments: Any?) -> FlutterError? {
    eventSink = nil
    return nil
  }
}
