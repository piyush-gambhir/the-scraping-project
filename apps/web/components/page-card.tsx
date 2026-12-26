import type { ReactNode } from "react";

import { asset } from "@/lib/asset";

/** Made-up web pages, and the data that comes out of them. */

const INK = "#171717";
const SOFT = "#6b6b6b";
const mono = { fontFamily: "var(--font-geist-mono)" };

const Address = ({
  children,
  back = "#f1f1ef",
  color = SOFT,
}: {
  children: string;
  back?: string;
  color?: string;
}) => (
  <>
    <rect x="8" y="7" width="184" height="13" rx="6.5" fill={back} />
    <text x="16" y="15.8" fontSize="5.4" fill={color} style={mono}>
      {children}
    </text>
  </>
);

type Token = [text: string, kind?: "key" | "value"];

const Json = ({
  name,
  lines,
  back,
  ink,
  soft,
  value,
}: {
  name: string;
  lines: Token[][];
  back: string;
  ink: string;
  soft: string;
  value: string;
}) => (
  <g style={mono}>
    <rect width="200" height="272" fill={back} />
    <text x="16" y="24" fontSize="6.4" fill={soft}>
      {name}
    </text>
    {lines.map((line, row) => (
      <text
        key={row}
        x={row === 0 || row === lines.length - 1 ? 16 : 25}
        y={48 + row * 14.6}
        fontSize="7.8"
        fill={ink}
        xmlSpace="preserve"
      >
        {line.map(([text, kind], index) => (
          <tspan
            key={index}
            fill={kind === "key" ? soft : kind === "value" ? value : ink}
          >
            {text}
          </tspan>
        ))}
      </text>
    ))}
  </g>
);

const CLOCK = Array.from({ length: 12 }, (_, hour) => hour * 30);

const ROWS = [
  ["Ash counter stool", "140.00"],
  ["Folding chair", "85.00"],
  ["Oak side table", "210.00"],
  ["Wall shelf", "64.00"],
  ["Bench, two seats", "320.00"],
  ["Paper pendant", "48.00"],
  ["Coat rail", "39.00"],
  ["Low armchair", "415.00"],
  ["Step stool", "72.00"],
  ["Round mirror", "118.00"],
];

const cards: ReactNode[] = [
  <g key="article">
    <rect width="200" height="272" fill="#fffdf8" />
    <Address>news.example/science/tide-clock</Address>
    <svg y="27" width="200" height="104" viewBox="0 0 200 104">
      <rect width="200" height="104" fill="#17324d" />
      <circle cx="158" cy="22" r="9" fill="#f6d9a0" />
      {[0, 1, 2, 3].map((row) => (
        <path
          key={row}
          d={`M-${10 + row * 9} ${72 + row * 9}q12-9 24 0t24 0 24 0 24 0 24 0 24 0 24 0 24 0 24 0 24 0V120H-40z`}
          fill={["#24587a", "#2f7391", "#4595a6", "#6db5b8"][row]}
        />
      ))}
      <circle cx="88" cy="50" r="36" fill="#f4e6c8" />
      <circle
        cx="88"
        cy="50"
        r="31"
        fill="none"
        stroke="#17324d"
        strokeWidth="1"
      />
      {CLOCK.map((turn) => (
        <path
          key={turn}
          d="M88 21v5"
          transform={`rotate(${turn} 88 50)`}
          stroke="#17324d"
          strokeWidth={turn % 90 ? 1 : 2.4}
        />
      ))}
      <path
        d="M88 50 73 37M88 50l18-11"
        stroke="#17324d"
        strokeWidth="2.6"
        strokeLinecap="round"
      />
      <path
        d="M88 56V26"
        stroke="#c8452d"
        strokeWidth="1.3"
        strokeLinecap="round"
      />
      <circle cx="88" cy="50" r="3" fill="#c8452d" />
    </svg>
    <text x="16" y="147" fontSize="6" fontWeight="600" fill="#a83a24">
      Science
    </text>
    <text
      fontSize="15.5"
      letterSpacing="-.3"
      fill={INK}
      style={{ fontFamily: "Georgia, serif" }}
    >
      <tspan x="16" y="164">
        A harbour town rebuilds
      </tspan>
      <tspan x="16" y="182">
        its 1880s tide clock
      </tspan>
    </text>
    <text x="16" y="197" fontSize="5.6" fill={SOFT}>
      By Ines Okafor, 14 March 2026
    </text>
    <text fontSize="6.4" fill="#3c3c3c">
      {[
        "Volunteers spent two winters recutting the gears by",
        "hand from the original drawings. The clock shows",
        "the height of the water, not the hour, and boats",
        "once left the harbour by it.",
      ].map((line, index) => (
        <tspan key={line} x="16" y={214 + index * 10}>
          {line}
        </tspan>
      ))}
    </text>
  </g>,
  <Json
    key="article-data"
    name="news_article.json"
    back="#c5f3d9"
    ink="#0d2e1e"
    soft="#3b7457"
    value="#0b6b3f"
    lines={[
      [["{"]],
      [['"headline": ', "key"]],
      [['  "A harbour town rebuilds']],
      [['   its 1880s tide clock",']],
      [['"author": ', "key"], ['"Ines Okafor",']],
      [['"publish_date": ', "key"], ['"2026-03-14",']],
      [['"category": ', "key"], ['"Science",']],
      [['"tags": ', "key"], ["["]],
      [['  "tides",']],
      [['  "engineering",']],
      [['  "restoration"']],
      [["]"]],
      [["}"]],
    ]}
  />,
  <g key="product">
    <rect width="200" height="272" fill="#fff" />
    <Address>shop.example/seating/ash-counter-stool</Address>
    <image
      href={asset("/stool.jpg")}
      y="27"
      width="200"
      height="138"
      preserveAspectRatio="xMidYMid slice"
    />
    <text x="16" y="181" fontSize="6.2" fill={SOFT}>
      Fernway
    </text>
    <text
      x="16"
      y="196"
      fontSize="13"
      fontWeight="600"
      letterSpacing="-.35"
      fill={INK}
    >
      Ash counter stool, 65 cm
    </text>
    <text x="16" y="209" fontSize="6.4" fill={INK}>
      ★ 4.7 out of 5
      <tspan dx="8" textDecoration="underline">
        218 reviews
      </tspan>
    </text>
    <text x="16" y="230" fontSize="14" fontWeight="600" fill={INK}>
      $140.00
      <tspan
        dx="7"
        fontSize="8.5"
        fontWeight="400"
        fill={SOFT}
        textDecoration="line-through"
      >
        $165.00
      </tspan>
    </text>
    <rect x="16" y="240" width="168" height="20" rx="4" fill={INK} />
    <text
      x="100"
      y="252.6"
      fontSize="7"
      fontWeight="500"
      textAnchor="middle"
      fill="#fff"
    >
      Add to basket
    </text>
  </g>,
  <Json
    key="product-data"
    name="ecommerce_product.json"
    back="#0f5c3a"
    ink="#ffffff"
    soft="#9bd8b8"
    value="#ffd98a"
    lines={[
      [["{"]],
      [['"title": ', "key"], ['"Ash counter']],
      [['   stool, 65 cm",']],
      [['"brand": ', "key"], ['"Fernway",']],
      [['"price": ', "key"], ["140.0", "value"], [","]],
      [['"original_price": ', "key"], ["165.0", "value"], [","]],
      [['"availability": ', "key"]],
      [['  "in_stock",']],
      [['"rating": ', "key"], ["4.7", "value"], [","]],
      [
        ['"review_count": ', "key"],
        ["218", "value"],
      ],
      [["}"]],
    ]}
  />,
  <g key="job">
    <rect width="200" height="272" fill="#fff" />
    <rect width="200" height="104" fill="#f7b733" />
    <g fill="none" stroke="#8a5a00" strokeWidth=".8" opacity=".55">
      {[10, 18, 27, 37, 48, 60, 73, 87].map((size) => (
        <ellipse
          key={size}
          cx="150"
          cy="72"
          rx={size * 1.35}
          ry={size * 0.8}
          transform="rotate(-18 150 72)"
        />
      ))}
      {[8, 15, 23, 32].map((size) => (
        <ellipse
          key={size}
          cx="30"
          cy="62"
          rx={size}
          ry={size * 0.7}
          transform="rotate(24 30 62)"
        />
      ))}
    </g>
    <rect y="104" width="200" height="168" fill="#fff" />
    <Address back="#ffffffb0" color="#5b3f05">
      careers.example/jobs/data-engineer
    </Address>
    <rect x="16" y="86" width="34" height="34" rx="8" fill="#1d3b36" />
    <path d="m24 111 9-17 9 17-9-5z" fill="#f7b733" />
    <text x="16" y="135" fontSize="6.4" fill={SOFT}>
      Northlight Maps
    </text>
    <text
      x="16"
      y="153"
      fontSize="17"
      fontWeight="600"
      letterSpacing="-.5"
      fill={INK}
    >
      Data engineer
    </text>
    <text x="16" y="167" fontSize="6.6" fill={SOFT}>
      Lisbon or remote
      <tspan dx="8">Full-time</tspan>
    </text>
    <text x="16" y="187" fontSize="10" fontWeight="600" fill={INK}>
      €62,000 to €78,000
    </text>
    <text x="16" y="207" fontSize="7" fontWeight="600" fill={INK}>
      What you bring
    </text>
    <text fontSize="6.6" fill="#3c3c3c">
      {["Python", "PostgreSQL", "Geospatial data"].map((line, index) => (
        <tspan key={line} x="16" y={219 + index * 11}>
          {line}
        </tspan>
      ))}
    </text>
  </g>,
  <g key="batch">
    <rect width="200" height="272" fill="#f3faf6" />
    <text x="16" y="24" fontSize="6.4" fill="#4d6b5b" style={mono}>
      results.csv
    </text>
    <rect y="34" width="200" height="18" fill="#cdeedb" />
    <g fontSize="6.4" fill="#0d2e1e" fontWeight="600">
      <text x="16" y="45.3">
        title
      </text>
      <text x="184" y="45.3" textAnchor="end">
        price
      </text>
    </g>
    {ROWS.map(([title, price], row) => (
      <g key={title} transform={`translate(0 ${52 + row * 20})`}>
        {row % 2 ? <rect width="200" height="20" fill="#e6f5ec" /> : null}
        <g fontSize="7.6" fill={INK}>
          <text x="16" y="12.8">
            {title}
          </text>
          <text x="184" y="12.8" textAnchor="end" style={mono}>
            {price}
          </text>
        </g>
      </g>
    ))}
  </g>,
];

export const PAGES = cards.map((card, index) => (
  <svg
    key={index}
    viewBox="0 0 200 272"
    className="block size-full"
    textRendering="geometricPrecision"
  >
    {card}
  </svg>
));
