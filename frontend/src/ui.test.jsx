import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { AnswerMarkdown } from "./components/Chat.jsx";

describe("Markdown answer rendering", () => {
  it("renders GFM content and replaces both citation forms with clickable badges", () => {
    const markup = renderToStaticMarkup(
      <AnswerMarkdown
        content={"**Direct answer.**\n\n### Details\n\n- First point\n- Second point\n\n| Item | Value |\n| --- | --- |\n| Due | Friday |\n\nSee 【1】 and [1]."}
        sources={[{ n: 1 }]}
        onCitation={vi.fn()}
      />
    );

    expect(markup).toContain("<strong>Direct answer.</strong>");
    expect(markup).toContain("<h3>Details</h3>");
    expect(markup).toContain("<ul>");
    expect(markup).toContain("<table>");
    expect(markup.match(/class="cite"/g)).toHaveLength(2);
    expect(markup).not.toContain("**");
    expect(markup).not.toContain("###");
    expect(markup).not.toContain("【1】");
    expect(markup).not.toContain("[1]");
  });
});
