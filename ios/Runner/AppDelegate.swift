import Flutter
import UIKit
import Photos

@main
@objc class AppDelegate: FlutterAppDelegate, FlutterImplicitEngineDelegate, PHPhotoLibraryChangeObserver {
  private let galleryChannelName = "com.caudylab.caudyclood/gallery_changes"
  private var eventChannel: FlutterEventChannel?
  private var eventSink: FlutterEventSink?
  private var assetFetchResult: PHFetchResult<PHAsset>?
  private var observing = false

  override func application(
    _ application: UIApplication,
    didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]?
  ) -> Bool {
    let launched = super.application(application, didFinishLaunchingWithOptions: launchOptions)
    if let controller = window?.rootViewController as? FlutterViewController {
      // Conserver le canal : s'il est libéré, le handler peut disparaître et
      // l'envoi d'événements peut provoquer un crash natif.
      let channel = FlutterEventChannel(name: galleryChannelName, binaryMessenger: controller.binaryMessenger)
      channel.setStreamHandler(self)
      eventChannel = channel
    }
    return launched
  }

  func didInitializeImplicitFlutterEngine(_ engineBridge: FlutterImplicitEngineBridge) {
    GeneratedPluginRegistrant.register(with: engineBridge.pluginRegistry)
  }

  private func startObserving() {
    guard !observing else { return }
    let options = PHFetchOptions()
    options.sortDescriptors = [NSSortDescriptor(key: "creationDate", ascending: false)]
    options.fetchLimit = 200
    assetFetchResult = PHAsset.fetchAssets(with: options)
    PHPhotoLibrary.shared().register(self)
    observing = true
  }

  private func stopObserving() {
    guard observing else { return }
    PHPhotoLibrary.shared().unregisterChangeObserver(self)
    observing = false
    assetFetchResult = nil
  }

  func photoLibraryDidChange(_ changeInstance: PHChange) {
    // Le callback peut arriver sur un thread quelconque : tout faire sur main.
    DispatchQueue.main.async { [weak self] in
      // En arrière-plan, ne pas réveiller le moteur Flutter : la sync
      // périodique ou le retour au premier plan reprendra le travail.
      guard UIApplication.shared.applicationState == .active,
            let self = self, let sink = self.eventSink else { return }
      var ids: [String] = []
      if let fetchResult = self.assetFetchResult,
         let details = changeInstance.changeDetails(for: fetchResult) {
        self.assetFetchResult = details.fetchResultAfterChanges
        ids = details.insertedObjects.map { $0.localIdentifier }
          + details.changedObjects.map { $0.localIdentifier }
      }
      // Un tableau vide signifie « rescan complet » côté Dart.
      sink(ids)
    }
  }

  deinit {
    if observing {
      PHPhotoLibrary.shared().unregisterChangeObserver(self)
    }
  }
}

extension AppDelegate: FlutterStreamHandler {
  func onListen(withArguments arguments: Any?, eventSink events: @escaping FlutterEventSink) -> FlutterError? {
    eventSink = events
    // N'enregistrer l'observateur que lorsque Dart écoute réellement :
    // évite d'envoyer des événements à un sink inexistant ou périmé.
    startObserving()
    return nil
  }

  func onCancel(withArguments arguments: Any?) -> FlutterError? {
    stopObserving()
    eventSink = nil
    return nil
  }
}
