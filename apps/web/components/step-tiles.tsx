import Image from "next/image";
import { Check, X } from "lucide-react";
import type { CSSProperties, ReactNode } from "react";
import { Play } from "@/components/play";
import { asset } from "@/lib/asset";

const delay = (ms: number) => ({ "--d": `${ms}ms` }) as CSSProperties;

const TILES: { title: string; detail: string; art: ReactNode }[] = [
  {
    title: "Open the page",
    detail:
      "A real browser loads it, so content added by JavaScript is there. It can scroll, follow pagination and close pop-ups.",
    art: (
      <>
        <div className="tile-card absolute inset-x-[10%] top-[14%] overflow-hidden">
          <p className="bg-surface-3 px-4 py-2.5 font-mono text-xs text-muted-foreground">
            shop.example/seating
          </p>
          <div className="grid grid-cols-3 gap-2.5 p-3">
            {["50% 40%", "20% 70%", "80% 20%"].map((position, index) => (
              <Image
                key={position}
                src={asset("/stool.jpg")}
                alt=""
                width={160}
                height={180}
                style={{ objectPosition: position, ...delay(index * 140) }}
                className="m-rise aspect-[4/5] rounded object-cover"
              />
            ))}
          </div>
        </div>
        <p className="m-dismiss tile-card absolute right-[6%] bottom-[14%] flex items-center gap-6 py-2.5 pr-3 pl-4 text-sm">
          Accept cookies?
          <X className="size-4 text-muted-foreground" />
        </p>
      </>
    ),
  },
  {
    title: "Read the fields",
    detail:
      "The page is compressed first, so fewer tokens go to the model. Then the model fills in your fields.",
    art: (
      <dl className="tile-card absolute inset-x-[12%] top-[16%] py-1.5 text-sm">
        {[
          ["title", "string", "Product name"],
          ["price", "float", "Current price"],
          ["rating", "float", "Average rating"],
          ["in_stock", "boolean", "Can be ordered"],
        ].map(([name, type, description], index) => (
          <div key={name} className="flex justify-between gap-3 px-4 py-2.5">
            <dt>
              <span className="font-mono text-[0.8125rem]">{name}</span>
              <span className="ml-2 text-muted-foreground max-lg:hidden">
                {description}
              </span>
            </dt>
            <dd className="m-type text-brand" style={delay(300 + index * 350)}>
              {type}
            </dd>
          </div>
        ))}
      </dl>
    ),
  },
  {
    title: "Check the result",
    detail:
      "Types, required fields, ranges and allowed values. Anything that fails is listed in validation_errors.",
    art: (
      <ul className="tile-card absolute inset-x-[12%] top-[16%] py-1.5 text-sm">
        {[
          ["title is text", true],
          ["price is above 0", true],
          ["rating is 5 or less", true],
          ["currency is missing", false],
        ].map(([label, passed], index) => (
          <li
            key={String(label)}
            className="flex items-center justify-between gap-3 px-4 py-2.5"
          >
            {label}
            {passed ? (
              <Check
                className="m-pop size-4 text-brand"
                style={delay(300 + index * 350)}
              />
            ) : (
              <X
                className="m-pop size-4 text-destructive"
                style={delay(300 + index * 350)}
              />
            )}
          </li>
        ))}
      </ul>
    ),
  },
];

export function StepTiles() {
  return (
    <ol className="mt-12 grid gap-x-6 gap-y-10 md:grid-cols-3">
      {TILES.map((tile) => (
        <li key={tile.title}>
          <Play className="tile" aria-hidden>
            {tile.art}
          </Play>
          <h3 className="display-3 mt-5">{tile.title}</h3>
          <p className="mt-1 text-[0.9375rem] leading-relaxed text-muted-foreground">
            {tile.detail}
          </p>
        </li>
      ))}
    </ol>
  );
}
