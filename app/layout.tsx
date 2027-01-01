import "./style.css";
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <head>
        <title>Silicon Studio</title>
      </head>
      <body>{children}</body>
    </html>
  );
}
