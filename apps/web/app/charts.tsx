"use client";
import {useEffect, useRef} from "react";
import type {EChartsOption} from "echarts";

export function Chart({option, label, onSelect, height = 260}: {option: EChartsOption; label: string; onSelect?: (name: string) => void; height?: number}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const target = ref.current;
    if (!target) return;
    let active = true;
    let cleanup: (() => void) | undefined;
    void import("echarts").then((echarts) => {
      if (!active) return;
      const chart = echarts.init(target, undefined, {renderer: "canvas"});
      chart.setOption({...option, animation: !window.matchMedia("(prefers-reduced-motion: reduce)").matches,
        textStyle: {fontFamily: "Geist Variable, sans-serif"},
        aria: {enabled: false}});
      chart.on("click", (event) => {if ("name" in event && typeof event.name === "string") onSelect?.(event.name);});
      const observer = new ResizeObserver(() => chart.resize());
      observer.observe(target);
      cleanup = () => {observer.disconnect(); chart.dispose();};
    });
    return () => {active = false; cleanup?.();};
  }, [option, onSelect]);
  return <div ref={ref} aria-label={label} role="img" style={{height}} className="chart"/>;
}
export const axisText = "#8294ad";
export const severityColors: Record<string, string> = {critical:"#fb687c", high:"#fb9d64", medium:"#f5c565", low:"#6caafc", informational:"#4fd2df"};
export const grid = {top: 16, right: 16, left: 52, bottom: 36};
export const tooltip = {backgroundColor:"#121d2e", borderColor:"#34435b", textStyle:{color:"#ebf2fb"}};
export function bars(data: {name: string; value: number}[], color = "#44cadd"): EChartsOption {
  return {grid:{...grid,bottom:63}, tooltip, xAxis:{type:"category", data:data.map(d => d.name), axisLabel:{color:axisText, rotate:22, width:100, overflow:"truncate"}, axisTick:{show:false}},
    yAxis:{type:"value", axisLabel:{color:axisText}, splitLine:{lineStyle:{color:"rgba(115,141,173,.18)"}}},
    series:[{type:"bar", data:data.map(d=>d.value), barMaxWidth:34, itemStyle:{color,borderRadius:[4,4,0,0]}}]};
}
