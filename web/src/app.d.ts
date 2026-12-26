declare global {
  namespace App {
    interface PageState {
      panel?: number; // how many popups deep this history entry is
    }
  }
}
export {};
