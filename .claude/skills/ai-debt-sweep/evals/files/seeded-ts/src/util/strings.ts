export class StringUtils {
  static slug(text: string): string {
    return text.trim().toLowerCase().replaceAll(" ", "-");
  }

  static title(text: string): string {
    return text.charAt(0).toUpperCase() + text.slice(1);
  }
}
