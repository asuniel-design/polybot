'use client';
import './globals.css';
import { DM_Sans, DM_Mono } from 'next/font/google';

const dmSans = DM_Sans({
  subsets: ['latin'],
  weight: ['400', '500', '600', '700'],
  variable: '--font-sans',
});
const dmMono = DM_Mono({
  subsets: ['latin'],
  weight: ['400', '500'],
  variable: '--font-mono',
});

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`h-full ${dmSans.variable} ${dmMono.variable}`} suppressHydrationWarning>
      <head><title>POLYBOT</title></head>
      <body className="h-full font-[family-name:var(--font-sans)]">{children}</body>
    </html>
  );
}
