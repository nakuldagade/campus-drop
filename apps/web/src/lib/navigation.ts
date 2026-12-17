/** Full-page navigation, isolated so tests can replace it. */
export const navigation = {
  assign(url: string): void {
    window.location.assign(url);
  },
};
